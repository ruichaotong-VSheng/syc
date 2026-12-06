"""SunPulse 核心单元测试（基于标准库 unittest，零额外依赖）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sunpulse.analyzers.backtest import PriceSeries
from sunpulse.analyzers.pipeline import AnalysisPipeline
from sunpulse.analyzers.rule_engine import RuleAnalyzer
from sunpulse.collectors.base import (
    is_justin_sun_related,
    parse_datetime_to_utc_iso,
    parse_rss_or_atom,
)
from sunpulse.config import Settings
from sunpulse.exporters.dashboard import write_dashboard
from sunpulse.exporters.reports import write_json_feed, write_markdown_report
from sunpulse.http_client import HttpClient
from sunpulse.models import Statement
from sunpulse.storage import PulseStorage


SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Crypto News</title>
    <item>
      <title>孙宇晨：比特币和波场稳定币将引领下一轮超级牛市周期</title>
      <link>https://example.com/news/1</link>
      <description><![CDATA[<p>孙宇晨在最新访谈中表示看好 BTC 与 TRX 稳定币支付增长。</p>]]></description>
      <pubDate>Sun, 06 Dec 2026 08:30:00 GMT</pubDate>
      <source>PANews</source>
    </item>
    <item>
      <title>Unrelated DeFi protocol launches update</title>
      <link>https://example.com/news/2</link>
      <description>Nothing about the founder here.</description>
      <pubDate>Sun, 06 Dec 2026 07:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


class SunPulseTestCase(unittest.TestCase):
    def test_rss_parsing_and_relevance(self) -> None:
        entries = parse_rss_or_atom(SAMPLE_RSS)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["published"], "2026-12-06T08:30:00Z")
        self.assertTrue(is_justin_sun_related(entries[0]["title"], entries[0]["description"]))
        self.assertFalse(is_justin_sun_related(entries[1]["title"], entries[1]["description"]))

    def test_datetime_normalization(self) -> None:
        self.assertEqual(
            parse_datetime_to_utc_iso("2026-12-06T16:00:00+08:00"),
            "2026-12-06T08:00:00Z",
        )

    def test_rule_analyzer_signals(self) -> None:
        analyzer = RuleAnalyzer()
        stmt = Statement(
            id=1,
            title="Justin Sun predicts Bitcoin supercycle and zero-fee TRON USDT growth",
            content="Justin Sun tweeted that BTC and TRX stablecoin adoption will surge to new ATH.",
            url="https://x.com/justinsuntron/status/1",
            source_name="X @justinsuntron",
            source_type="x",
            published_at="2026-12-06T08:00:00Z",
        )
        res = analyzer.analyze(stmt)
        self.assertIn("BTC", res.assets)
        self.assertIn("TRX", res.assets)
        self.assertIn("USDT", res.assets)
        self.assertIn("稳定币/支付", res.narratives)
        self.assertEqual(res.speech_type, "市场预判")
        self.assertGreaterEqual(res.sentiment_score, 65)
        self.assertIn(res.sentiment_label, ("bullish", "hype"))

    def test_storage_dedup_and_full_export_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "data" / "test.db"
            out_dir = root / "docs"

            storage = PulseStorage(db_path)
            s1 = Statement(
                title="孙宇晨预测今年牛市继续，波场稳定币规模创历史新高",
                content="看好 BTC、TRX 与 USDD 生态增长。",
                url="https://example.com/a",
                source_name="PANews",
                source_type="news",
                published_at="2026-12-06T09:00:00Z",
            )
            s2 = Statement(
                title="孙宇晨回应某稳定币流动性争议并辟谣不实传闻",
                content="呼吁市场警惕 FUD 与造谣风险。",
                url="https://example.com/b",
                source_name="X @justinsuntron",
                source_type="x",
                published_at="2026-12-05T10:00:00Z",
            )
            # 重复写入应自动去重
            new1, skip1 = storage.upsert_statements([s1, s2])
            self.assertEqual((new1, skip1), (2, 0))
            new2, skip2 = storage.upsert_statements([s1])
            self.assertEqual((new2, skip2), (0, 1))

            settings = Settings(db_path=db_path, output_dir=out_dir)
            pipeline = AnalysisPipeline(settings, storage, HttpClient(timeout=5))
            an_res = pipeline.run(limit=10)
            self.assertEqual(an_res["total_processed"], 2)

            timeline = storage.get_timeline(limit=10)
            # 验证严格按发布时间倒序
            self.assertEqual(timeline[0]["url"], "https://example.com/a")
            self.assertEqual(timeline[1]["url"], "https://example.com/b")

            brief = pipeline.build_market_brief(timeline, [])
            html_file = write_dashboard(out_dir / "index.html", brief, timeline)
            md_file = write_markdown_report(out_dir / "latest_report.md", brief, timeline)
            json_file = write_json_feed(out_dir / "feed.json", brief, timeline)

            self.assertTrue(html_file.is_file())
            self.assertIn("SunPulse", html_file.read_text(encoding="utf-8"))
            self.assertTrue(md_file.is_file())
            parsed_feed = json.loads(json_file.read_text(encoding="utf-8"))
            self.assertEqual(len(parsed_feed["items"]), 2)


    def test_price_series_lookup(self) -> None:
        series = PriceSeries([(1000, 0.20), (1000 + 86400, 0.22), (1000 + 86400 * 7, 0.25)])
        p0 = series.price_at(1100)
        p24 = series.price_at(1100 + 86400)
        p7d = series.price_at(1100 + 86400 * 7)
        self.assertEqual(p0, 0.20)
        self.assertEqual(p24, 0.22)
        self.assertEqual(p7d, 0.25)


if __name__ == "__main__":
    unittest.main()
