"""双引擎分析调度与全局市场风向研报聚合管线。"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sunpulse.analyzers.llm_engine import LLMAnalyzer
from sunpulse.analyzers.rule_engine import RuleAnalyzer
from sunpulse.config import Settings
from sunpulse.http_client import HttpClient
from sunpulse.models import MarketBrief, utc_now_iso
from sunpulse.storage import PulseStorage


class AnalysisPipeline:
    def __init__(self, settings: Settings, storage: PulseStorage, http: HttpClient) -> None:
        self.settings = settings
        self.storage = storage
        self.rule_engine = RuleAnalyzer()
        self.llm_engine = LLMAnalyzer(settings, http)

    def run(self, limit: int = 120, force: bool = False) -> dict[str, Any]:
        """分析所有待分析言论。若配置了 LLM_API_KEY，则对最新 N 条执行 LLM 深度解读并融合规则结果。"""
        items = self.storage.get_unanalyzed_statements(
            limit=limit,
            include_rule_for_llm_upgrade=self.llm_engine.enabled,
            force_all=force,
        )
        llm_budget = self.settings.llm_max_items_per_run if self.llm_engine.enabled else 0
        llm_used = 0
        rule_used = 0
        llm_errors: list[str] = []

        for stmt in items:
            rule_res = self.rule_engine.analyze(stmt)
            if llm_budget > 0:
                try:
                    final_res = self.llm_engine.analyze(stmt, fallback=rule_res)
                    self.storage.save_analysis(final_res)
                    llm_used += 1
                    llm_budget -= 1
                    continue
                except Exception as exc:
                    llm_errors.append(f"id={stmt.id}: {type(exc).__name__}: {exc}")
                    # 若首次 API 调用直接失败（如 Key 无效/网络不通），剩余条数快速降级到本地引擎
                    if llm_used == 0:
                        llm_budget = 0
            self.storage.save_analysis(rule_res)
            rule_used += 1

        return {
            "total_processed": llm_used + rule_used,
            "llm_hybrid_count": llm_used,
            "rule_only_count": rule_used,
            "llm_errors": llm_errors,
        }

    def build_market_brief(self, timeline: list[dict[str, Any]], market_quotes: list[dict[str, Any]]) -> MarketBrief:
        """基于最新时间线聚合计算 SunPulse 指数、热门标的/赛道和全局市场预测提示。"""
        now = datetime.now(timezone.utc)
        cutoff_24h = now - timedelta(hours=24)
        cutoff_7d = now - timedelta(days=7)

        recent_24h = 0
        recent_7d = 0
        asset_counter: Counter[str] = Counter()
        narrative_counter: Counter[str] = Counter()
        label_counter: Counter[str] = Counter()

        # 时间衰减加权计算综合 SunPulse 情绪温度计（越新的发言权重越高）
        weighted_sum = 0.0
        weight_total = 0.0
        window = timeline[:40]
        for idx, item in enumerate(window):
            pub = self._parse_iso(item["published_at"])
            if pub >= cutoff_24h:
                recent_24h += 1
            if pub >= cutoff_7d:
                recent_7d += 1

            a = item["analysis"]
            weight = max(0.25, 1.0 - idx * 0.02)
            if pub >= cutoff_24h:
                weight *= 1.35
            weighted_sum += a["sentiment_score"] * weight
            weight_total += weight

            label_counter[a["sentiment_label"]] += 1
            for asset in a.get("assets", []):
                asset_counter[asset] += 1
            for narr in a.get("narratives", []):
                narrative_counter[narr] += 1

        pulse_score = int(round(weighted_sum / weight_total)) if weight_total > 0 else 50
        pulse_regime = self._regime_from_score(pulse_score, label_counter)

        top_assets = [{"name": k, "count": v} for k, v in asset_counter.most_common(8)]
        top_narratives = [{"name": k, "count": v} for k, v in narrative_counter.most_common(6)]

        # 优先尝试 LLM 深度综合研报，无 Key 或失败则使用本地规则研报
        engine_used = "rule"
        llm_brief = None
        if self.llm_engine.enabled and timeline:
            try:
                llm_brief = self.llm_engine.synthesize_brief(timeline)
                if llm_brief:
                    engine_used = "hybrid"
            except Exception:
                llm_brief = None

        if llm_brief:
            headline = str(llm_brief.get("headline_takeaway", "")).strip()
            bullish_signals = [str(x) for x in llm_brief.get("bullish_signals", []) if x][:3]
            risk_warnings = [str(x) for x in llm_brief.get("risk_warnings", []) if x][:3]
            contrarian_note = str(llm_brief.get("contrarian_note", "")).strip()
        else:
            headline, bullish_signals, risk_warnings, contrarian_note = self._rule_brief(
                pulse_score, pulse_regime, top_assets, top_narratives, window, label_counter
            )

        return MarketBrief(
            generated_at=utc_now_iso(),
            engine=engine_used,
            pulse_score=pulse_score,
            pulse_regime=pulse_regime,
            total_analyzed=len(timeline),
            recent_24h_count=recent_24h,
            recent_7d_count=recent_7d,
            top_assets=top_assets,
            top_narratives=top_narratives,
            headline_takeaway=headline,
            bullish_signals=bullish_signals,
            risk_warnings=risk_warnings,
            contrarian_note=contrarian_note,
            market_quotes=market_quotes,
        )

    @staticmethod
    def _parse_iso(ts: str) -> datetime:
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            return datetime(1970, 1, 1, tzinfo=timezone.utc)

    @staticmethod
    def _regime_from_score(score: int, labels: Counter[str]) -> str:
        if labels.get("defensive", 0) >= 4 and score < 50:
            return "防御公关 / 争议发酵"
        if score >= 75:
            return "极度乐观 / 密集造势"
        if score >= 60:
            return "积极看多 / 叙事催化"
        if score <= 35:
            return "偏空承压 / 风险避险"
        if score <= 46:
            return "谨慎偏弱 / 噪音偏多"
        return "中性蓄势 / 观察主线"

    @staticmethod
    def _rule_brief(
        pulse_score: int,
        pulse_regime: str,
        top_assets: list[dict[str, Any]],
        top_narratives: list[dict[str, Any]],
        window: list[dict[str, Any]],
        labels: Counter[str],
    ) -> tuple[str, list[str], list[str], str]:
        lead_assets = "、".join(a["name"] for a in top_assets[:3]) or "BTC / TRX"
        lead_narrs = "、".join(n["name"] for n in top_narratives[:2]) or "主流加密叙事"

        headline = (
            f"当前 SunPulse 情绪温度 {pulse_score}/100（{pulse_regime}），"
            f"近期孙宇晨全网发声核心聚焦 {lead_assets} 及「{lead_narrs}」主线。"
        )

        bullish_signals: list[str] = []
        risk_warnings: list[str] = []

        for item in window:
            a = item["analysis"]
            if a["sentiment_label"] in ("bullish", "hype") and len(bullish_signals) < 3:
                bullish_signals.append(f"[{item['published_at'][:10]}] {item['title'][:65]} → {a['market_hint']}")
            elif a["sentiment_label"] in ("bearish", "defensive") and len(risk_warnings) < 3:
                risk_warnings.append(f"[{item['published_at'][:10]}] {item['title'][:65]} → {a['market_hint']}")

        if not bullish_signals:
            bullish_signals.append(
                f"核心提及标的集中在 {lead_assets}，可重点跟踪其链上交易量与波场生态资金流是否同步放大。"
            )
        if not risk_warnings:
            risk_warnings.append(
                "当前暂无集中性负面危机发言，但需持续监控监管博弈、稳定币储备及交易所流动性相关动态。"
            )

        hype_ratio = (labels.get("hype", 0) / max(1, len(window))) * 100
        if pulse_score >= 75 or hype_ratio >= 25:
            contrarian_note = (
                "【情绪极值提醒】近期造势与高调看多密度偏高。历史经验显示，孙宇晨对大周期叙事嗅觉极敏锐，"
                "但短期极度造势阶段往往伴随剧烈插针或利好兑现，建议将本信号作为“赛道雷达”而非无脑追高依据。"
            )
        elif pulse_score <= 42:
            contrarian_note = (
                "【博弈观察】当舆论围绕争议/辟谣集中发酵、情绪压至低位时，反而需留意错杀与情绪反转窗口，"
                "建议等待链上资金企稳及官方实质性回应落地后再做仓位决策。"
            )
        else:
            contrarian_note = (
                "【先行雷达视角】当前情绪处于理性区间，最值得关注的是他连续多次重复提及的新叙事或新资产，"
                "往往领先市场主流资金 1~4 周形成共识；建议结合 BTC 趋势与链上 TVL 交叉验证。"
            )

        return headline, bullish_signals, risk_warnings, contrarian_note
