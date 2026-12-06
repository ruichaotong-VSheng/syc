"""孙宇晨言论发布后 24h / 7d 市场涨跌幅历史回测模块。

核心功能：
1. 自动拉取 BTC 与 TRX 的多周期历史 K 线（4h 高精度 + 1d 长周期，优先 Gate.io，降级 Yahoo Finance）。
2. 对每条非花边言论，按发布时间 t0 匹配入场价，计算 t0+24h 与 t0+7d 的真实涨跌幅 (%)。
3. 分组统计三大核心假设的真实胜率与均值收益：
   - 先行看多组 (bullish / 市场预判)：发布后 24h/7d 做多胜率与平均收益
   - 高调造势组 (hype / 情绪 >= 70)：验证是“继续冲高”还是“短期见顶反向指标”
   - 争议/防御组 (defensive / bearish)：验证恐慌发酵后的下探幅度或超跌反弹概率
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from sunpulse.http_client import HttpClient
from sunpulse.models import utc_now_iso


@dataclass
class StatementBacktest:
    statement_id: int
    btc_entry: float | None = None
    btc_ret_24h: float | None = None
    btc_ret_7d: float | None = None
    trx_entry: float | None = None
    trx_ret_24h: float | None = None
    trx_ret_7d: float | None = None
    evaluated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BucketStats:
    label: str
    description: str
    sample_24h: int = 0
    sample_7d: int = 0
    trx_win_rate_24h: float | None = None
    trx_avg_ret_24h: float | None = None
    trx_win_rate_7d: float | None = None
    trx_avg_ret_7d: float | None = None
    btc_win_rate_24h: float | None = None
    btc_avg_ret_24h: float | None = None
    btc_win_rate_7d: float | None = None
    btc_avg_ret_7d: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BacktestReport:
    generated_at: str
    price_source: str
    evaluated_count: int
    matured_24h_count: int
    matured_7d_count: int
    verdict: str
    buckets: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PriceSeries:
    """按时间戳升序排列的价格序列，支持二分查找任意时刻价格。"""

    def __init__(self, points: list[tuple[int, float]]) -> None:
        dedup = dict(points)
        sorted_pts = sorted(dedup.items(), key=lambda x: x[0])
        self.timestamps = [p[0] for p in sorted_pts]
        self.prices = [p[1] for p in sorted_pts]

    @property
    def max_ts(self) -> int:
        return self.timestamps[-1] if self.timestamps else 0

    @property
    def min_ts(self) -> int:
        return self.timestamps[0] if self.timestamps else 0

    def price_at(self, target_ts: int, max_tolerance_sec: int = 86400 * 2) -> float | None:
        if not self.timestamps or target_ts < self.min_ts - max_tolerance_sec:
            return None
        if target_ts > self.max_ts + 3600 * 6:
            return None

        idx = bisect.bisect_left(self.timestamps, target_ts)
        candidates: list[tuple[int, float]] = []
        if idx < len(self.timestamps):
            candidates.append((abs(self.timestamps[idx] - target_ts), self.prices[idx]))
        if idx > 0:
            candidates.append((abs(self.timestamps[idx - 1] - target_ts), self.prices[idx - 1]))
        if not candidates:
            return None
        dist, price = min(candidates, key=lambda x: x[0])
        if dist > max_tolerance_sec:
            return None
        return price


class HistoricalBacktester:
    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def load_series(self, symbol: str) -> tuple[PriceSeries, str]:
        """合并 1d 长周期（近 1000 天）与 4h 高精度（近 166 天）K 线。"""
        pts: list[tuple[int, float]] = []
        src = "unavailable"
        try:
            daily = self._fetch_gateio_klines(f"{symbol}_USDT", "1d", 1000)
            four_h = self._fetch_gateio_klines(f"{symbol}_USDT", "4h", 1000)
            pts.extend(daily)
            pts.extend(four_h)
            if pts:
                return PriceSeries(pts), "Gate.io"
        except Exception:
            pass

        try:
            yahoo_pts = self._fetch_yahoo_daily(f"{symbol}-USD")
            if yahoo_pts:
                return PriceSeries(yahoo_pts), "Yahoo Finance"
        except Exception:
            pass

        return PriceSeries([]), src

    def _fetch_gateio_klines(
        self, pair: str, interval: str, limit: int
    ) -> list[tuple[int, float]]:
        url = (
            f"https://api.gateio.ws/api/v4/spot/candlesticks"
            f"?currency_pair={pair}&interval={interval}&limit={limit}"
        )
        rows = self.http.get_json(url)
        points: list[tuple[int, float]] = []
        for r in rows:
            ts = int(r[0])
            close_p = float(r[2])
            if close_p > 0:
                points.append((ts, close_p))
        return points

    def _fetch_yahoo_daily(self, ticker: str) -> list[tuple[int, float]]:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=2y&interval=1d"
        data = self.http.get_json(url)
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
        points: list[tuple[int, float]] = []
        for ts, c in zip(timestamps, closes):
            if ts and c:
                points.append((int(ts), float(c)))
        return points

    def evaluate_timeline(
        self, timeline: list[dict[str, Any]]
    ) -> tuple[list[StatementBacktest], BacktestReport]:
        btc_series, btc_src = self.load_series("BTC")
        trx_series, trx_src = self.load_series("TRX")
        source_name = btc_src if btc_src != "unavailable" else trx_src

        now_ts = int(datetime.now(timezone.utc).timestamp())
        results: list[StatementBacktest] = []

        for item in timeline:
            pub_ts = self._iso_to_ts(item["published_at"])
            if pub_ts <= 0:
                continue

            btc_0 = btc_series.price_at(pub_ts)
            trx_0 = trx_series.price_at(pub_ts)

            btc_24h = None
            trx_24h = None
            if pub_ts + 86400 <= now_ts:
                p_b24 = btc_series.price_at(pub_ts + 86400, max_tolerance_sec=3600 * 16)
                p_t24 = trx_series.price_at(pub_ts + 86400, max_tolerance_sec=3600 * 16)
                if btc_0 and p_b24:
                    btc_24h = round((p_b24 - btc_0) / btc_0 * 100.0, 2)
                if trx_0 and p_t24:
                    trx_24h = round((p_t24 - trx_0) / trx_0 * 100.0, 2)

            btc_7d = None
            trx_7d = None
            if pub_ts + 86400 * 7 <= now_ts:
                p_b7d = btc_series.price_at(pub_ts + 86400 * 7, max_tolerance_sec=86400 * 2)
                p_t7d = trx_series.price_at(pub_ts + 86400 * 7, max_tolerance_sec=86400 * 2)
                if btc_0 and p_b7d:
                    btc_7d = round((p_b7d - btc_0) / btc_0 * 100.0, 2)
                if trx_0 and p_t7d:
                    trx_7d = round((p_t7d - trx_0) / trx_0 * 100.0, 2)

            results.append(
                StatementBacktest(
                    statement_id=item["id"],
                    btc_entry=btc_0,
                    btc_ret_24h=btc_24h,
                    btc_ret_7d=btc_7d,
                    trx_entry=trx_0,
                    trx_ret_24h=trx_24h,
                    trx_ret_7d=trx_7d,
                )
            )

        bt_map = {r.statement_id: r for r in results}
        summary = self._summarize_buckets(timeline, bt_map, source_name)
        return results, summary

    def _summarize_buckets(
        self,
        timeline: list[dict[str, Any]],
        bt_map: dict[int, StatementBacktest],
        source_name: str,
    ) -> BacktestReport:
        groups: dict[str, tuple[str, list[StatementBacktest]]] = {
            "先行看多 / 预判信号": (
                "情绪为看多 (bullish) 或类型为市场预判的发言",
                [],
            ),
            "高调造势 / 亢奋极值": (
                "情绪为造势 (hype) 或情绪分 >= 70 的发言（检验是否过热回调）",
                [],
            ),
            "中性生态 / 常规动态": (
                "常规生态建设、合作与中性行业观点",
                [],
            ),
            "争议辟谣 / 风险防御": (
                "涉及监管博弈、争议回应或偏空预警的发言",
                [],
            ),
        }

        matured_24h = 0
        matured_7d = 0

        for item in timeline:
            a = item["analysis"]
            if a.get("speech_type") == "花边/非市场":
                continue
            bt = bt_map.get(item["id"])
            if not bt:
                continue
            if bt.trx_ret_24h is not None or bt.btc_ret_24h is not None:
                matured_24h += 1
            if bt.trx_ret_7d is not None or bt.btc_ret_7d is not None:
                matured_7d += 1

            label = a.get("sentiment_label", "neutral")
            score = a.get("sentiment_score", 50)
            stype = a.get("speech_type", "")

            if label == "hype" or score >= 70:
                groups["高调造势 / 亢奋极值"][1].append(bt)
            elif label == "bullish" or stype == "市场预判":
                groups["先行看多 / 预判信号"][1].append(bt)
            elif label in ("bearish", "defensive"):
                groups["争议辟谣 / 风险防御"][1].append(bt)
            else:
                groups["中性生态 / 常规动态"][1].append(bt)

        bucket_list: list[BucketStats] = []
        for name, (desc, rows) in groups.items():
            bucket_list.append(self._calc_bucket(name, desc, rows))

        verdict = self._build_verdict(bucket_list, matured_24h, matured_7d)
        return BacktestReport(
            generated_at=utc_now_iso(),
            price_source=source_name,
            evaluated_count=len(bt_map),
            matured_24h_count=matured_24h,
            matured_7d_count=matured_7d,
            verdict=verdict,
            buckets=[b.to_dict() for b in bucket_list],
        )

    @staticmethod
    def _calc_bucket(name: str, desc: str, rows: list[StatementBacktest]) -> BucketStats:
        t24 = [r.trx_ret_24h for r in rows if r.trx_ret_24h is not None]
        t7 = [r.trx_ret_7d for r in rows if r.trx_ret_7d is not None]
        b24 = [r.btc_ret_24h for r in rows if r.btc_ret_24h is not None]
        b7 = [r.btc_ret_7d for r in rows if r.btc_ret_7d is not None]

        def _wr(vals: list[float]) -> float | None:
            if not vals:
                return None
            return round(sum(1 for v in vals if v > 0) / len(vals) * 100.0, 1)

        def _avg(vals: list[float]) -> float | None:
            if not vals:
                return None
            return round(sum(vals) / len(vals), 2)

        return BucketStats(
            label=name,
            description=desc,
            sample_24h=max(len(t24), len(b24)),
            sample_7d=max(len(t7), len(b7)),
            trx_win_rate_24h=_wr(t24),
            trx_avg_ret_24h=_avg(t24),
            trx_win_rate_7d=_wr(t7),
            trx_avg_ret_7d=_avg(t7),
            btc_win_rate_24h=_wr(b24),
            btc_avg_ret_24h=_avg(b24),
            btc_win_rate_7d=_wr(b7),
            btc_avg_ret_7d=_avg(b7),
        )

    @staticmethod
    def _build_verdict(buckets: list[BucketStats], m24: int, m7: int) -> str:
        if m24 == 0:
            return "历史回测行情数据暂未就绪，等待网络恢复后自动重算。"
        by_name = {b.label: b for b in buckets}
        bull = by_name.get("先行看多 / 预判信号")
        hype = by_name.get("高调造势 / 亢奋极值")
        parts = [f"已完成 {m24} 条 24h 样本与 {m7} 条 7d 样本实盘回测："]
        if bull and bull.sample_7d >= 2 and bull.trx_win_rate_7d is not None:
            parts.append(
                f"「先行看多/预判」组发布后 7d TRX 上涨胜率 {bull.trx_win_rate_7d}%（均值 {bull.trx_avg_ret_7d:+.2f}%），"
                f"BTC 7d 胜率 {bull.btc_win_rate_7d or 0}%（均值 {(bull.btc_avg_ret_7d or 0.0):+.2f}%）；"
            )
        if hype and hype.sample_24h >= 1 and hype.trx_avg_ret_24h is not None:
            parts.append(
                f"「高调造势」组 24h TRX 均值 {hype.trx_avg_ret_24h:+.2f}%（样本 {hype.sample_24h} 条）。"
            )
        return " ".join(parts)

    @staticmethod
    def _iso_to_ts(iso_str: str) -> int:
        try:
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
            return int(dt.timestamp())
        except Exception:
            return 0
