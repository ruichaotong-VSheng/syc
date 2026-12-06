"""Markdown 每日市场风向简报与标准 JSON Feed 导出器。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sunpulse.models import MarketBrief

CN_TZ = timezone(timedelta(hours=8))


def _fmt_cn(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(CN_TZ).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_str[:16]


def write_markdown_report(
    output_path: Path, brief: MarketBrief, timeline: list[dict[str, Any]], top_n: int = 25
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "# SunPulse · 孙宇晨全网言论与市场风向简报",
        "",
        f"- **更新时间**：{_fmt_cn(brief.generated_at)} (UTC+8)",
        f"- **分析引擎**：`{brief.engine}`",
        f"- **SunPulse 情绪温度**：**{brief.pulse_score} / 100**（{brief.pulse_regime}）",
        f"- **采集统计**：近 24h `{brief.recent_24h_count}` 条 · 近 7 天 `{brief.recent_7d_count}` 条 · 累计分析 `{brief.total_analyzed}` 条",
        "",
        "## 一、核心市场判断",
        "",
        f"> {brief.headline_takeaway}",
        "",
        "### 前瞻看多 / 叙事催化线索",
        *[f"- {s}" for s in brief.bullish_signals],
        "",
        "### 风险预警 / 争议观察点",
        *[f"- {w}" for w in brief.risk_warnings],
        "",
        "### 反向指标与操作验证建议",
        f"- {brief.contrarian_note}",
        "",
    ]

    if brief.top_assets or brief.top_narratives:
        assets_str = " · ".join(f"`${a['name']}` ({a['count']})" for a in brief.top_assets[:8])
        narrs_str = " · ".join(f"`{n['name']}` ({n['count']})" for n in brief.top_narratives[:6])
        lines.extend(
            [
                "## 二、高频提及标的与叙事热度",
                "",
                f"- **高频标的**：{assets_str or '暂无'}",
                f"- **核心赛道**：{narrs_str or '暂无'}",
                "",
            ]
        )

    if brief.backtest and brief.backtest.get("buckets"):
        bt = brief.backtest
        lines.extend(
            [
                f"## 二（附）、言论发布后 24h / 7d 真实涨跌幅历史回测（数据源：{bt.get('price_source', 'Gate.io')}）",
                "",
                f"> {bt.get('verdict', '')}",
                "",
                "| 信号分组 | 样本 (24h/7d) | TRX +24h 胜率(均值) | TRX +7d 胜率(均值) | BTC +24h 胜率(均值) | BTC +7d 胜率(均值) |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for b in bt["buckets"]:
            def _fc(wr: Any, avg: Any) -> str:
                if wr is None or avg is None:
                    return "样本待满"
                return f"{wr:.1f}% ({avg:+.2f}%)"

            lines.append(
                f"| {b['label']} | {b['sample_24h']}/{b['sample_7d']} | "
                f"{_fc(b['trx_win_rate_24h'], b['trx_avg_ret_24h'])} | "
                f"{_fc(b['trx_win_rate_7d'], b['trx_avg_ret_7d'])} | "
                f"{_fc(b['btc_win_rate_24h'], b['btc_avg_ret_24h'])} | "
                f"{_fc(b['btc_win_rate_7d'], b['btc_avg_ret_7d'])} |"
            )
        lines.append("")

    lines.extend(["## 三、最新发言时间线（按时间倒序）", ""])
    for idx, item in enumerate(timeline[:top_n], 1):
        a = item["analysis"]
        tags = " ".join(f"`${x}`" for x in a.get("assets", []))
        lines.extend(
            [
                f"### {idx}. [{item['title']}]({item['url']})",
                f"- **时间**：{_fmt_cn(item['published_at'])} (UTC+8) | **来源**：{item['source_name']} (`{item['source_type']}`) | "
                f"**类型**：{a['speech_type']} | **情绪**：`{a['sentiment_label']}` ({a['sentiment_score']}/100)",
                f"- **要点**：{a['summary']}",
                f"- **市场提示**：{a['market_hint']}",
                f"- **关联标的**：{tags or '无明确单一标的'}",
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "*免责声明：本简报由 SunPulse 自动化采集并生成，仅用于信息聚合与市场情绪研究，不构成任何投资建议 (DYOR)。*",
            "",
        ]
    )
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def write_json_feed(output_path: Path, brief: MarketBrief, timeline: list[dict[str, Any]]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "brief": brief.to_dict(),
        "items": timeline,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path
