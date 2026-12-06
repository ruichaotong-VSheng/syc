"""高颜值单文件暗黑量化看板导出器 (docs/index.html)。

无外部 CDN 依赖，离线或部署到 GitHub Pages 均可秒开，支持：
- SunPulse 综合情绪温度计 (SVG)
- AI / 规则市场风向研判与反向指标提示
- 高频标的与叙事赛道交互筛选
- 按最新时间倒序排列的全网发言时间线（支持关键词搜索 + 来源/情绪/标的联动过滤）
"""

from __future__ import annotations

import html
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sunpulse.models import MarketBrief

CN_TZ = timezone(timedelta(hours=8))


def _to_cn_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(CN_TZ).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_str[:16]


def _score_color(score: int) -> str:
    if score >= 75:
        return "#f59e0b"
    if score >= 60:
        return "#10b981"
    if score <= 35:
        return "#ef4444"
    if score <= 46:
        return "#f97316"
    return "#38bdf8"


def render_dashboard_html(brief: MarketBrief, timeline: list[dict[str, Any]]) -> str:
    score = max(0, min(100, brief.pulse_score))
    accent = _score_color(score)

    # 计算半圆仪表盘弧长（半径 108，半圆周长 pi * 108 ≈ 339.29）
    radius = 108
    half_circ = math.pi * radius
    dash_offset = half_circ * (1 - score / 100.0)
    # 指针末端坐标（180度到0度）
    angle_rad = math.pi * (1 - score / 100.0)
    cx, cy = 140, 128
    px = cx + (radius - 14) * math.cos(angle_rad)
    py = cy - (radius - 14) * math.sin(angle_rad)

    updated_cn = _to_cn_time(brief.generated_at) + " UTC+8"
    engine_badge = "AI + 规则双引擎" if brief.engine == "hybrid" else "本地量化规则引擎（零 API 成本）"

    # 构造行情条 HTML
    quote_pills = []
    for q in brief.market_quotes:
        chg = q.get("change_24h_pct", 0.0)
        chg_cls = "chg-up" if chg >= 0 else "chg-down"
        sign = "+" if chg >= 0 else ""
        price = q.get("price_usd", 0.0)
        if price < 0.001:
            price_fmt = f"${price:.8f}"
        elif price < 5:
            price_fmt = f"${price:,.4f}"
        else:
            price_fmt = f"${price:,.2f}"
        quote_pills.append(
            f'<div class="quote-pill"><span class="q-sym">{html.escape(str(q["symbol"]))}</span>'
            f'<span class="q-price">{price_fmt}</span>'
            f'<span class="{chg_cls}">{sign}{chg:.2f}%</span></div>'
        )
    quotes_html = (
        "".join(quote_pills)
        if quote_pills
        else '<div class="quote-pill muted">行情快照待接入（可配置代理或由 GitHub Actions 自动拉取）</div>'
    )

    # 准备前端交互 JSON 数据（安全转义 </script>）
    client_items = []
    for item in timeline:
        a = item["analysis"]
        bt = item.get("backtest") or {}
        client_items.append(
            {
                "id": item["id"],
                "title": item["title"],
                "url": item["url"],
                "source_name": item["source_name"],
                "source_type": item["source_type"],
                "published_cn": _to_cn_time(item["published_at"]),
                "published_at": item["published_at"],
                "language": item["language"],
                "engine": a["engine"],
                "sentiment_label": a["sentiment_label"],
                "sentiment_score": a["sentiment_score"],
                "speech_type": a["speech_type"],
                "assets": a["assets"],
                "narratives": a["narratives"],
                "summary": a["summary"],
                "market_hint": a["market_hint"],
                "btc_ret_24h": bt.get("btc_ret_24h"),
                "btc_ret_7d": bt.get("btc_ret_7d"),
                "trx_ret_24h": bt.get("trx_ret_24h"),
                "trx_ret_7d": bt.get("trx_ret_7d"),
            }
        )

    safe_items_json = json.dumps(client_items, ensure_ascii=False).replace("</", "<\\/")

    # 构造 24h / 7d 历史回测验证台 HTML
    bt_info = brief.backtest or {}
    bt_verdict = html.escape(str(bt_info.get("verdict") or "正在聚合历史 K 线回测数据..."))
    bt_source = html.escape(str(bt_info.get("price_source") or "Gate.io"))
    bt_rows_html = []
    for b in bt_info.get("buckets", []):
        def _fmt_cell(wr: Any, avg: Any) -> str:
            if wr is None or avg is None:
                return '<span class="muted">样本待满</span>'
            cls = "chg-up" if avg >= 0 else "chg-down"
            sign = "+" if avg >= 0 else ""
            return f'<strong>{wr:.1f}%</strong> <span class="{cls}">({sign}{avg:.2f}%)</span>'

        bt_rows_html.append(
            f"<tr>"
            f"<td><strong>{html.escape(str(b['label']))}</strong><div class='muted' style='font-size:0.74rem;'>{html.escape(str(b['description']))}</div></td>"
            f"<td>{b.get('sample_24h', 0)} / {b.get('sample_7d', 0)}</td>"
            f"<td>{_fmt_cell(b.get('trx_win_rate_24h'), b.get('trx_avg_ret_24h'))}</td>"
            f"<td>{_fmt_cell(b.get('trx_win_rate_7d'), b.get('trx_avg_ret_7d'))}</td>"
            f"<td>{_fmt_cell(b.get('btc_win_rate_24h'), b.get('btc_avg_ret_24h'))}</td>"
            f"<td>{_fmt_cell(b.get('btc_win_rate_7d'), b.get('btc_avg_ret_7d'))}</td>"
            f"</tr>"
        )
    backtest_table_html = "".join(bt_rows_html) or '<tr><td colspan="6" class="muted">暂无回测分组数据</td></tr>'

    bullish_li = "".join(f"<li>{html.escape(x)}</li>" for x in brief.bullish_signals)
    risk_li = "".join(f"<li>{html.escape(x)}</li>" for x in brief.risk_warnings)

    top_assets_html = "".join(
        f'<button class="chip chip-asset" data-asset="{html.escape(a["name"])}">'
        f'<span>${html.escape(a["name"])}</span><span class="cnt">{a["count"]}</span></button>'
        for a in brief.top_assets
    ) or '<span class="muted">暂无高频标的</span>'

    top_narratives_html = "".join(
        f'<button class="chip chip-narr" data-narr="{html.escape(n["name"])}">'
        f'<span>{html.escape(n["name"])}</span><span class="cnt">{n["count"]}</span></button>'
        for n in brief.top_narratives
    ) or '<span class="muted">暂无热点叙事</span>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SunPulse · 孙宇晨全网言论追踪与市场风向雷达</title>
  <style>
    :root {{
      --bg: #070b14;
      --panel: rgba(15, 23, 42, 0.86);
      --panel-solid: #0f172a;
      --border: rgba(148, 163, 184, 0.14);
      --text: #f1f5f9;
      --muted: #94a3b8;
      --bull: #10b981;
      --hype: #f59e0b;
      --neutral: #38bdf8;
      --defensive: #f97316;
      --bear: #ef4444;
      --accent: {accent};
    }}
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{
      min-height: 100vh;
      background:
        radial-gradient(circle at 18% 0%, rgba(56, 189, 248, 0.14), transparent 38%),
        radial-gradient(circle at 82% 0%, rgba(245, 158, 11, 0.12), transparent 36%),
        var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Inter", "Microsoft YaHei", sans-serif;
      padding: 24px 18px 60px;
      line-height: 1.55;
    }}
    .container {{ max-width: 1180px; margin: 0 auto; }}
    .header {{
      display: flex; justify-content: space-between; align-items: flex-start;
      flex-wrap: wrap; gap: 14px; margin-bottom: 18px;
      padding-bottom: 16px; border-bottom: 1px solid var(--border);
    }}
    .brand h1 {{
      font-size: 1.7rem; font-weight: 900; letter-spacing: -0.02em;
      background: linear-gradient(90deg, #f8fafc, #fbbf24 55%, #38bdf8);
      -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    }}
    .brand p {{ color: var(--muted); font-size: 0.88rem; margin-top: 4px; }}
    .meta-bar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .pill {{
      background: rgba(255, 255, 255, 0.05); border: 1px solid var(--border);
      padding: 6px 12px; border-radius: 999px; font-size: 0.8rem; color: #cbd5e1;
      display: inline-flex; align-items: center; gap: 6px;
    }}
    .live-dot {{
      width: 8px; height: 8px; border-radius: 50%;
      background: #10b981; box-shadow: 0 0 10px #10b981;
    }}
    .quotes-strip {{
      display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 18px;
    }}
    .quote-pill {{
      background: var(--panel); border: 1px solid var(--border);
      padding: 8px 14px; border-radius: 12px; font-size: 0.84rem;
      display: inline-flex; align-items: center; gap: 10px;
    }}
    .q-sym {{ font-weight: 800; color: #f8fafc; }}
    .q-price {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #e2e8f0; }}
    .chg-up {{ color: var(--bull); font-weight: 700; }}
    .chg-down {{ color: var(--bear); font-weight: 700; }}
    .muted {{ color: var(--muted); font-size: 0.84rem; }}

    .grid-top {{
      display: grid; grid-template-columns: 340px 1fr; gap: 18px; margin-bottom: 18px;
    }}
    @media (max-width: 900px) {{
      .grid-top {{ grid-template-columns: 1fr; }}
    }}
    .card {{
      background: var(--panel); border: 1px solid var(--border);
      border-radius: 20px; padding: 20px 22px;
      backdrop-filter: blur(12px); box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
    }}
    .card-title {{
      font-size: 0.92rem; font-weight: 800; color: #cbd5e1;
      text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 12px;
      display: flex; align-items: center; justify-content: space-between;
    }}
    .gauge-box {{ display: flex; flex-direction: column; align-items: center; text-align: center; }}
    .gauge-svg {{ width: 280px; height: 148px; overflow: visible; }}
    .score-big {{
      font-size: 3rem; font-weight: 900; color: var(--accent);
      line-height: 1; margin-top: -12px;
    }}
    .regime-badge {{
      margin-top: 10px; padding: 5px 14px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.06); border: 1px solid var(--accent);
      color: #f8fafc; font-weight: 700; font-size: 0.88rem;
    }}
    .mini-stats {{
      width: 100%; display: grid; grid-template-columns: repeat(3, 1fr);
      gap: 8px; margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--border);
    }}
    .mini-stat .num {{ font-size: 1.2rem; font-weight: 800; color: #f8fafc; }}
    .mini-stat .lbl {{ font-size: 0.74rem; color: var(--muted); }}

    .takeaway {{
      font-size: 1.04rem; font-weight: 700; color: #f8fafc;
      padding: 12px 14px; border-radius: 12px;
      background: linear-gradient(90deg, rgba(56, 189, 248, 0.12), rgba(245, 158, 11, 0.08));
      border-left: 3px solid var(--accent); margin-bottom: 14px;
    }}
    .signal-cols {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 14px;
    }}
    @media (max-width: 720px) {{
      .signal-cols {{ grid-template-columns: 1fr; }}
    }}
    .signal-box {{
      background: rgba(255, 255, 255, 0.03); border: 1px solid var(--border);
      border-radius: 12px; padding: 12px 14px;
    }}
    .signal-box h4 {{ font-size: 0.82rem; margin-bottom: 8px; }}
    .signal-box.bull h4 {{ color: var(--bull); }}
    .signal-box.risk h4 {{ color: var(--bear); }}
    .signal-box ul {{ padding-left: 16px; font-size: 0.84rem; color: #cbd5e1; }}
    .signal-box li {{ margin-bottom: 6px; }}
    .contrarian-box {{
      background: rgba(245, 158, 11, 0.09); border: 1px solid rgba(245, 158, 11, 0.3);
      border-radius: 12px; padding: 11px 14px; font-size: 0.85rem; color: #fde68a;
    }}

    .radar-grid {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 18px;
    }}
    @media (max-width: 820px) {{
      .radar-grid {{ grid-template-columns: 1fr; }}
    }}
    .chip-wrap {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .chip {{
      cursor: pointer; border: 1px solid var(--border); background: rgba(255,255,255,0.04);
      color: #e2e8f0; border-radius: 999px; padding: 6px 12px; font-size: 0.82rem;
      display: inline-flex; align-items: center; gap: 7px; transition: all .15s;
    }}
    .chip:hover, .chip.active {{
      border-color: #38bdf8; background: rgba(56, 189, 248, 0.18); color: #fff;
    }}
    .chip .cnt {{
      background: rgba(255,255,255,0.1); padding: 1px 7px; border-radius: 999px; font-size: 0.74rem;
    }}

    .controls {{
      display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
      margin-bottom: 16px;
    }}
    .search-input {{
      flex: 1; min-width: 220px; background: rgba(15, 23, 42, 0.9);
      border: 1px solid var(--border); color: #f8fafc; padding: 9px 14px;
      border-radius: 10px; font-size: 0.88rem; outline: none;
    }}
    .search-input:focus {{ border-color: #38bdf8; }}
    .filter-group {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .fbtn {{
      cursor: pointer; border: 1px solid var(--border); background: rgba(255,255,255,0.04);
      color: #cbd5e1; padding: 7px 12px; border-radius: 9px; font-size: 0.8rem;
    }}
    .fbtn.active {{ background: #38bdf8; color: #06101f; border-color: #38bdf8; font-weight: 700; }}

    .timeline {{ display: flex; flex-direction: column; gap: 12px; }}
    .item-card {{
      background: rgba(15, 23, 42, 0.78); border: 1px solid var(--border);
      border-radius: 16px; padding: 16px 18px; transition: border-color .15s;
    }}
    .item-card:hover {{ border-color: rgba(56, 189, 248, 0.45); }}
    .item-head {{
      display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
      justify-content: space-between; margin-bottom: 8px; font-size: 0.78rem;
    }}
    .item-left-meta {{ display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }}
    .badge {{
      padding: 3px 9px; border-radius: 6px; font-weight: 700; font-size: 0.74rem;
    }}
    .src-news {{ background: rgba(56, 189, 248, 0.16); color: #7dd3fc; }}
    .src-x {{ background: rgba(168, 85, 247, 0.2); color: #d8b4fe; }}
    .src-youtube {{ background: rgba(239, 68, 68, 0.2); color: #fca5a5; }}
    .sent-bullish {{ background: rgba(16, 185, 129, 0.18); color: #6ee7b7; }}
    .sent-hype {{ background: rgba(245, 158, 11, 0.2); color: #fcd34d; }}
    .sent-neutral {{ background: rgba(148, 163, 184, 0.18); color: #cbd5e1; }}
    .sent-defensive {{ background: rgba(249, 115, 22, 0.2); color: #fdba74; }}
    .sent-bearish {{ background: rgba(239, 68, 68, 0.2); color: #fca5a5; }}
    .item-title {{
      font-size: 1.02rem; font-weight: 800; color: #f8fafc; text-decoration: none;
      display: inline-block; margin-bottom: 6px;
    }}
    .item-title:hover {{ color: #38bdf8; text-decoration: underline; }}
    .item-summary {{ font-size: 0.87rem; color: #cbd5e1; margin-bottom: 9px; }}
    .hint-box {{
      background: rgba(56, 189, 248, 0.08); border-left: 3px solid #38bdf8;
      padding: 8px 12px; border-radius: 0 8px 8px 0; font-size: 0.84rem;
      color: #e0f2fe; margin-bottom: 10px;
    }}
    .tags-row {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .tag-asset {{
      font-size: 0.74rem; padding: 2px 8px; border-radius: 6px;
      background: rgba(245, 158, 11, 0.14); color: #fcd34d; font-weight: 700;
    }}
    .tag-narr {{
      font-size: 0.74rem; padding: 2px 8px; border-radius: 6px;
      background: rgba(255, 255, 255, 0.06); color: #cbd5e1;
    }}
    .bt-table-wrap {{ overflow-x: auto; margin-top: 10px; }}
    .bt-table {{
      width: 100%; border-collapse: collapse; font-size: 0.83rem; text-align: left;
    }}
    .bt-table th, .bt-table td {{
      padding: 10px 12px; border-bottom: 1px solid var(--border);
    }}
    .bt-table th {{ color: var(--muted); font-size: 0.76rem; text-transform: uppercase; }}
    .ret-strip {{
      display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 9px; font-size: 0.76rem;
    }}
    .ret-pill {{
      padding: 2px 9px; border-radius: 6px;
      background: rgba(255, 255, 255, 0.04); border: 1px solid var(--border);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    }}
    .footer {{
      margin-top: 32px; text-align: center; color: var(--muted); font-size: 0.78rem;
      padding-top: 16px; border-top: 1px solid var(--border);
    }}
  </style>
</head>
<body>
  <div class="container">
    <header class="header">
      <div class="brand">
        <h1>SunPulse · 孙宇晨言论与市场风向雷达</h1>
        <p>按最新时间全网聚合加密媒体、X (@justinsuntron) 与访谈动态，提炼叙事趋势与市场预测提示</p>
      </div>
      <div class="meta-bar">
        <span class="pill"><span class="live-dot"></span>更新于 {html.escape(updated_cn)}</span>
        <span class="pill">{html.escape(engine_badge)}</span>
      </div>
    </header>

    <div class="quotes-strip">{quotes_html}</div>

    <section class="grid-top">
      <div class="card gauge-box">
        <div class="card-title" style="width:100%;">
          <span>SunPulse 综合情绪温度</span>
          <span style="font-size:0.74rem;color:var(--muted);">0 悲观 · 100 亢奋</span>
        </div>
        <svg class="gauge-svg" viewBox="0 0 280 148">
          <defs>
            <linearGradient id="gaugeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stop-color="#ef4444" />
              <stop offset="45%" stop-color="#38bdf8" />
              <stop offset="75%" stop-color="#10b981" />
              <stop offset="100%" stop-color="#f59e0b" />
            </linearGradient>
          </defs>
          <path d="M 32 128 A 108 108 0 0 1 248 128" fill="none" stroke="rgba(148,163,184,0.16)" stroke-width="16" stroke-linecap="round" />
          <path d="M 32 128 A 108 108 0 0 1 248 128" fill="none" stroke="url(#gaugeGrad)" stroke-width="16" stroke-linecap="round"
                stroke-dasharray="{half_circ:.2f}" stroke-dashoffset="{dash_offset:.2f}" />
          <line x1="{cx}" y1="{cy}" x2="{px:.1f}" y2="{py:.1f}" stroke="#f8fafc" stroke-width="3" stroke-linecap="round" />
          <circle cx="{cx}" cy="{cy}" r="6" fill="#f8fafc" />
        </svg>
        <div class="score-big">{score}</div>
        <div class="regime-badge">{html.escape(brief.pulse_regime)}</div>
        <div class="mini-stats">
          <div class="mini-stat"><div class="num">{brief.recent_24h_count}</div><div class="lbl">近 24h 动态</div></div>
          <div class="mini-stat"><div class="num">{brief.recent_7d_count}</div><div class="lbl">近 7 天动态</div></div>
          <div class="mini-stat"><div class="num">{brief.total_analyzed}</div><div class="lbl">累计分析</div></div>
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <span>综合市场分析与预测提示</span>
          <span style="font-size:0.74rem;color:var(--muted);">仅供参考 · 非投资建议</span>
        </div>
        <div class="takeaway">{html.escape(brief.headline_takeaway)}</div>
        <div class="signal-cols">
          <div class="signal-box bull">
            <h4>前瞻看多 / 叙事催化线索</h4>
            <ul>{bullish_li}</ul>
          </div>
          <div class="signal-box risk">
            <h4>风险预警 / 争议观察点</h4>
            <ul>{risk_li}</ul>
          </div>
        </div>
        <div class="contrarian-box">{html.escape(brief.contrarian_note)}</div>
      </div>
    </section>

    <section class="card" style="margin-bottom:18px;">
      <div class="card-title">
        <span>孙宇晨言论回测验证台（发布后 24h / 7d 真实涨跌幅胜率）</span>
        <span style="font-size:0.74rem;color:var(--muted);">K线数据源：{bt_source} · 上涨胜率 (平均收益)</span>
      </div>
      <div class="takeaway" style="margin-bottom:10px;font-size:0.92rem;">{bt_verdict}</div>
      <div class="bt-table-wrap">
        <table class="bt-table">
          <thead>
            <tr>
              <th>信号分组</th>
              <th>样本数 (24h / 7d)</th>
              <th>TRX +24h 胜率</th>
              <th>TRX +7d 胜率</th>
              <th>BTC +24h 胜率</th>
              <th>BTC +7d 胜率</th>
            </tr>
          </thead>
          <tbody>{backtest_table_html}</tbody>
        </table>
      </div>
    </section>

    <section class="radar-grid">
      <div class="card">
        <div class="card-title"><span>高频提及标的（点击筛选）</span><button class="fbtn" id="clearChipBtn" style="padding:3px 9px;font-size:0.74rem;">重置筛选</button></div>
        <div class="chip-wrap">{top_assets_html}</div>
      </div>
      <div class="card">
        <div class="card-title"><span>核心叙事赛道热度（点击筛选）</span></div>
        <div class="chip-wrap">{top_narratives_html}</div>
      </div>
    </section>

    <section class="card">
      <div class="card-title">
        <span>全网最新发言时间线</span>
        <span id="visibleCount" style="font-size:0.78rem;color:var(--muted);"></span>
      </div>
      <div class="controls">
        <input id="searchInput" class="search-input" type="text" placeholder="搜索标题、观点、标的（如 TRX / BTC / 稳定币 / AI）..." />
        <div class="filter-group" id="sourceFilters">
          <button class="fbtn active" data-source="all">全部来源</button>
          <button class="fbtn" data-source="news">新闻媒体</button>
          <button class="fbtn" data-source="x">X 推文</button>
          <button class="fbtn" data-source="youtube">访谈/视频</button>
        </div>
        <div class="filter-group" id="sentimentFilters">
          <button class="fbtn active" data-sent="all">全部情绪</button>
          <button class="fbtn" data-sent="bullish">看多</button>
          <button class="fbtn" data-sent="hype">造势</button>
          <button class="fbtn" data-sent="neutral">中性</button>
          <button class="fbtn" data-sent="defensive">防御</button>
          <button class="fbtn" data-sent="bearish">偏空</button>
        </div>
      </div>
      <div id="timeline" class="timeline"></div>
    </section>

    <footer class="footer">
      SunPulse Open Source Project (MIT License) · 本项目仅对公开信息进行自动化聚合与情绪量化分析，不构成任何投资或交易建议，请独立研究 (DYOR)。
    </footer>
  </div>

  <script>
    const ITEMS = {safe_items_json};
    const SENT_NAMES = {{
      bullish: "看多",
      hype: "高调造势",
      neutral: "中性",
      defensive: "回应/防御",
      bearish: "偏空/风险"
    }};
    const SRC_NAMES = {{
      news: "新闻",
      x: "X",
      youtube: "访谈/视频"
    }};

    const state = {{ query: "", source: "all", sent: "all", asset: "", narr: "" }};

    function esc(str) {{
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }}

    function render() {{
      const q = state.query.trim().toLowerCase();
      const filtered = ITEMS.filter(it => {{
        if (state.source !== "all" && it.source_type !== state.source) return false;
        if (state.sent !== "all" && it.sentiment_label !== state.sent) return false;
        if (state.asset && !(it.assets || []).includes(state.asset)) return false;
        if (state.narr && !(it.narratives || []).includes(state.narr)) return false;
        if (q) {{
          const hay = (it.title + " " + it.summary + " " + it.market_hint + " " +
                       (it.assets || []).join(" ") + " " + (it.narratives || []).join(" ") + " " + it.source_name).toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      document.getElementById("visibleCount").textContent = `显示 ${{filtered.length}} / ${{ITEMS.length}} 条（按最新时间倒序）`;
      const box = document.getElementById("timeline");
      if (!filtered.length) {{
        box.innerHTML = '<div class="muted" style="padding:24px;text-align:center;">没有匹配当前筛选条件的言论记录。</div>';
        return;
      }}

      box.innerHTML = filtered.map(it => {{
        const assetTags = (it.assets || []).map(a => `<span class="tag-asset">$${{esc(a)}}</span>`).join("");
        const narrTags = (it.narratives || []).map(n => `<span class="tag-narr">#${{esc(n)}}</span>`).join("");
        const sentName = SENT_NAMES[it.sentiment_label] || it.sentiment_label;
        const srcName = SRC_NAMES[it.source_type] || it.source_type;
        function fmtRet(lbl, val) {{
          if (val === null || val === undefined) return "";
          const cls = val >= 0 ? "chg-up" : "chg-down";
          const sign = val >= 0 ? "+" : "";
          return `<span class="ret-pill">${{lbl}}: <strong class="${{cls}}">${{sign}}${{val.toFixed(2)}}%</strong></span>`;
        }}
        const retPills = [
          fmtRet("TRX +24h", it.trx_ret_24h),
          fmtRet("TRX +7d", it.trx_ret_7d),
          fmtRet("BTC +24h", it.btc_ret_24h),
          fmtRet("BTC +7d", it.btc_ret_7d),
        ].filter(Boolean).join("");
        const retRow = retPills ? `<div class="ret-strip">${{retPills}}</div>` : "";
        return `
          <article class="item-card">
            <div class="item-head">
              <div class="item-left-meta">
                <span class="badge src-${{esc(it.source_type)}}">${{esc(srcName)}} · ${{esc(it.source_name)}}</span>
                <span class="badge sent-${{esc(it.sentiment_label)}}">${{esc(sentName)}} · ${{it.sentiment_score}}分</span>
                <span class="badge" style="background:rgba(255,255,255,0.06);color:#e2e8f0;">${{esc(it.speech_type)}}</span>
              </div>
              <span class="muted">${{esc(it.published_cn)}} (UTC+8)</span>
            </div>
            <a class="item-title" href="${{esc(it.url)}}" target="_blank" rel="noopener noreferrer">${{esc(it.title)}}</a>
            <p class="item-summary">${{esc(it.summary)}}</p>
            <div class="hint-box"><strong>市场提示：</strong>${{esc(it.market_hint)}}</div>
            ${{retRow}}
            <div class="tags-row">${{assetTags}}${{narrTags}}</div>
          </article>
        `;
      }}).join("");
    }}

    document.getElementById("searchInput").addEventListener("input", e => {{
      state.query = e.target.value;
      render();
    }});

    document.querySelectorAll("#sourceFilters .fbtn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll("#sourceFilters .fbtn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        state.source = btn.dataset.source;
        render();
      }});
    }});

    document.querySelectorAll("#sentimentFilters .fbtn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll("#sentimentFilters .fbtn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        state.sent = btn.dataset.sent;
        render();
      }});
    }});

    document.querySelectorAll(".chip-asset").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const val = btn.dataset.asset;
        state.asset = state.asset === val ? "" : val;
        document.querySelectorAll(".chip-asset").forEach(b => b.classList.toggle("active", b.dataset.asset === state.asset));
        render();
      }});
    }});

    document.querySelectorAll(".chip-narr").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const val = btn.dataset.narr;
        state.narr = state.narr === val ? "" : val;
        document.querySelectorAll(".chip-narr").forEach(b => b.classList.toggle("active", b.dataset.narr === state.narr));
        render();
      }});
    }});

    document.getElementById("clearChipBtn").addEventListener("click", () => {{
      state.asset = ""; state.narr = ""; state.query = ""; state.source = "all"; state.sent = "all";
      document.getElementById("searchInput").value = "";
      document.querySelectorAll(".chip").forEach(b => b.classList.remove("active"));
      document.querySelectorAll("#sourceFilters .fbtn").forEach(b => b.classList.toggle("active", b.dataset.source === "all"));
      document.querySelectorAll("#sentimentFilters .fbtn").forEach(b => b.classList.toggle("active", b.dataset.sent === "all"));
      render();
    }});

    render();
  </script>
</body>
</html>
"""


def write_dashboard(output_path: Path, brief: MarketBrief, timeline: list[dict[str, Any]]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_dashboard_html(brief, timeline), encoding="utf-8")
    return output_path
