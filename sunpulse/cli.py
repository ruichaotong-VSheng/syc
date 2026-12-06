"""SunPulse 统一命令行入口。

支持子命令：
- sunpulse run      全流程执行（全网采集 -> 双引擎分析 -> 生成看板/Markdown/JSON -> 可选 Webhook 推送）
- sunpulse collect  仅执行全网采集与去重入库
- sunpulse analyze  仅对未分析言论执行双引擎分析
- sunpulse build    仅基于数据库生成最新看板与简报
- sunpulse stats    查看数据库统计与最新 5 条言论
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from sunpulse import __version__
from sunpulse.analyzers import AnalysisPipeline, HistoricalBacktester
from sunpulse.collectors import (
    MarketSnapshotCollector,
    NewsRSSCollector,
    TwitterXCollector,
    YouTubeInterviewCollector,
)
from sunpulse.config import Settings
from sunpulse.exporters import write_dashboard, write_json_feed, write_markdown_report
from sunpulse.http_client import HttpClient
from sunpulse.models import MarketBrief, utc_now_iso
from sunpulse.storage import PulseStorage


def run_collect(
    settings: Settings, storage: PulseStorage, http: HttpClient, sources: set[str]
) -> dict[str, Any]:
    collectors = []
    if "news" in sources:
        collectors.append(NewsRSSCollector(settings, http))
    if "x" in sources:
        collectors.append(TwitterXCollector(settings, http))
    if "youtube" in sources:
        collectors.append(YouTubeInterviewCollector(settings, http))

    total_new = 0
    total_skipped = 0
    summary: dict[str, Any] = {}

    for col in collectors:
        print(f"🔍 正在采集 [{col.name}] ...")
        rep = col.collect()
        new_cnt, skip_cnt = storage.upsert_statements(rep.items)
        total_new += new_cnt
        total_skipped += skip_cnt
        summary[col.name] = {
            "fetched": len(rep.items),
            "new": new_cnt,
            "skipped": skip_cnt,
            "active_channels": rep.active_channels,
            "errors": rep.errors,
        }
        print(
            f"   ✓ 抓取 {len(rep.items)} 条 | 新增 {new_cnt} 条 | 去重跳过 {skip_cnt} 条 "
            f"| 活跃源 {len(rep.active_channels)} 个"
        )
        if rep.errors:
            print(f"   ⚠ 部分源暂不可达 ({len(rep.errors)} 个，已自动降级跳过)")

    # 尝试同步行情快照
    quotes, market_src = MarketSnapshotCollector(http).fetch()
    if quotes:
        storage.save_market_quotes(quotes)
        print(f"📈 已同步 BTC/ETH/TRX 行情快照（来源: {market_src}）")
    else:
        print("📉 行情快照接口暂不可达（已跳过，不影响言论采集）")

    return {
        "total_new": total_new,
        "total_skipped": total_skipped,
        "collectors": summary,
        "market_source": market_src,
    }


def send_webhook_if_configured(settings: Settings, http: HttpClient, brief: MarketBrief) -> None:
    if not settings.webhook_url:
        return
    text = (
        f"【SunPulse 孙宇晨市场风向更新】\n"
        f"综合情绪：{brief.pulse_score}/100（{brief.pulse_regime}）\n"
        f"核心结论：{brief.headline_takeaway}\n"
        f"反向提示：{brief.contrarian_note}"
    )
    # 兼容飞书/钉钉/Discord/通用 JSON Webhook
    payload = {
        "msg_type": "text",
        "content": {"text": text},
        "text": text,
    }
    try:
        http.post_json(settings.webhook_url, payload, timeout=10)
        print("📣 已推送最新简报至 Webhook")
    except Exception as exc:
        print(f"⚠ Webhook 推送失败: {exc}")


def run_backtest(storage: PulseStorage, http: HttpClient, limit: int = 260) -> dict[str, Any]:
    timeline = storage.get_timeline(limit=limit)
    if not timeline:
        return {}
    print("📊 正在拉取 BTC & TRX 历史 K 线并执行 24h / 7d 信号胜率回测 ...")
    backtester = HistoricalBacktester(http)
    bt_items, bt_report = backtester.evaluate_timeline(timeline)
    storage.save_backtests(bt_items)
    print(f"   ✓ {bt_report.verdict}")
    return bt_report.to_dict()


def run_build(
    settings: Settings,
    storage: PulseStorage,
    http: HttpClient,
    limit: int = 150,
    with_backtest: bool = True,
) -> MarketBrief:
    bt_summary: dict[str, Any] = {}
    if with_backtest:
        bt_summary = run_backtest(storage, http, limit=max(limit, 260))

    pipeline = AnalysisPipeline(settings, storage, http)
    timeline = storage.get_timeline(limit=limit)
    quotes = storage.get_market_quotes()
    if not quotes:
        fresh_quotes, market_src = MarketSnapshotCollector(http).fetch()
        if fresh_quotes:
            storage.save_market_quotes(fresh_quotes)
            quotes = storage.get_market_quotes()
            print(f"📈 已同步 BTC/ETH/TRX/HTX 行情快照（来源: {market_src}）")

    brief = pipeline.build_market_brief(timeline, quotes)
    brief.backtest = bt_summary

    out_dir = settings.output_dir
    html_path = write_dashboard(out_dir / "index.html", brief, timeline)
    md_path = write_markdown_report(out_dir / "latest_report.md", brief, timeline)
    json_path = write_json_feed(out_dir / "feed.json", brief, timeline)

    print(f"🎨 已生成可视化看板: {html_path}")
    print(f"📝 已生成 Markdown 简报: {md_path}")
    print(f"📦 已导出 JSON Feed: {json_path}")
    return brief


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sunpulse",
        description="SunPulse · 孙宇晨全网公开言论采集与市场情绪风向标",
    )
    parser.add_argument("--version", action="version", version=f"sunpulse {__version__}")
    parser.add_argument(
        "--workdir",
        type=Path,
        default=None,
        help="项目根目录（用于查找 .env、data/ 和 docs/，默认当前工作目录）",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    for cmd in ("run", "collect"):
        p = sub.add_parser(cmd, help="全流程运行" if cmd == "run" else "仅执行全网采集")
        p.add_argument(
            "--sources",
            default="news,x,youtube",
            help="启用的数据源，逗号分隔，可选: news,x,youtube（默认全部）",
        )
        p.add_argument("--limit", type=int, default=120, help="看板与分析最大条数（默认 120）")

    p_an = sub.add_parser("analyze", help="仅对未分析言论执行双引擎分析")
    p_an.add_argument("--limit", type=int, default=120, help="单次最多分析条数")
    p_an.add_argument("--force", action="store_true", help="强制重新分析最新 N 条记录")

    p_build = sub.add_parser("build", help="生成最新看板、历史回测、Markdown 简报与 JSON Feed")
    p_build.add_argument("--limit", type=int, default=150, help="展示最新条数")

    p_bt = sub.add_parser("backtest", help="单独执行言论发布后 24h / 7d BTC & TRX 胜率回测")
    p_bt.add_argument("--limit", type=int, default=260, help="回测样本条数")

    sub.add_parser("stats", help="查看数据库统计与最新言论预览")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    settings = Settings.load(args.workdir)
    storage = PulseStorage(settings.db_path)
    http = HttpClient(timeout=settings.http_timeout)

    if args.command == "collect":
        sources = {s.strip().lower() for s in args.sources.split(",") if s.strip()}
        run_collect(settings, storage, http, sources)
        return 0

    if args.command == "analyze":
        pipeline = AnalysisPipeline(settings, storage, http)
        res = pipeline.run(limit=args.limit, force=args.force)
        print(
            f"🧠 分析完成：共处理 {res['total_processed']} 条 "
            f"(AI混合 {res['llm_hybrid_count']} 条 / 本地规则 {res['rule_only_count']} 条)"
        )
        if res.get("llm_errors"):
            print(f"   ⚠ AI 引擎暂不可用，已自动降级为本地规则引擎：{res['llm_errors'][0]}")
        return 0

    if args.command == "build":
        run_build(settings, storage, http, limit=args.limit)
        return 0

    if args.command == "backtest":
        run_backtest(storage, http, limit=args.limit)
        return 0

    if args.command == "stats":
        stats = storage.get_stats()
        print("📊 SunPulse 数据库状态：")
        print(f"   - 总言论数：{stats['total_statements']}")
        print(f"   - 已分析数：{stats['analyzed_statements']}")
        print(f"   - 来源分布：{stats['by_source_type']}")
        print(f"   - 最新时间：{stats['latest_published_at']}")
        recent = storage.get_timeline(limit=5)
        if recent:
            print("\n🕒 最新 5 条动态：")
            for idx, item in enumerate(recent, 1):
                a = item["analysis"]
                print(
                    f"   {idx}. [{item['published_at'][:16]}] ({item['source_type']}/{a['sentiment_label']}:{a['sentiment_score']}) "
                    f"{item['title']}"
                )
        return 0

    if args.command == "run":
        sources = {s.strip().lower() for s in args.sources.split(",") if s.strip()}
        col_res = run_collect(settings, storage, http, sources)
        pipeline = AnalysisPipeline(settings, storage, http)
        an_res = pipeline.run(limit=args.limit)
        print(
            f"🧠 双引擎分析完成：处理 {an_res['total_processed']} 条 "
            f"(AI混合 {an_res['llm_hybrid_count']} 条 / 本地规则 {an_res['rule_only_count']} 条)"
        )
        if an_res.get("llm_errors"):
            print(f"   ⚠ AI 引擎暂不可用，已自动降级为本地规则引擎：{an_res['llm_errors'][0]}")
        brief = run_build(settings, storage, http, limit=args.limit)
        storage.log_run(utc_now_iso(), col_res, col_res["total_new"], an_res["total_processed"])
        send_webhook_if_configured(settings, http, brief)
        print(f"\n✅ SunPulse 本轮运行完成！综合情绪温度：{brief.pulse_score}/100（{brief.pulse_regime}）")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
