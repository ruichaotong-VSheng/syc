"""加密与财经主流媒体聚合采集器。

默认接入：
- Google News 中文专题检索（精准聚合律动、PANews、Foresight、金色财经、吴说等中文媒体报道）
- Google News 英文专题检索（精准聚合 CoinDesk、The Block、Decrypt、Bloomberg、Reuters 等）
- 加密垂直媒体直连 RSS（PANews、Cointelegraph、Decrypt、CryptoSlate、Bitcoinist、CoinDesk）
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass

from sunpulse.collectors.base import (
    BaseCollector,
    CollectReport,
    detect_language,
    is_justin_sun_related,
    parse_rss_or_atom,
)
from sunpulse.models import Statement


@dataclass(frozen=True)
class NewsFeedSpec:
    name: str
    url: str
    pre_filtered: bool = False  # Google News 关键词搜索结果本身已围绕孙宇晨


def build_default_news_feeds() -> list[NewsFeedSpec]:
    zh_q1 = urllib.parse.quote("孙宇晨")
    zh_q2 = urllib.parse.quote("孙宇晨 (发言 OR 预测 OR 市场 OR 比特币 OR 波场 OR HTX OR 稳定币)")
    en_q1 = urllib.parse.quote('"Justin Sun" (crypto OR TRON OR TRX OR HTX OR Bitcoin OR market)')
    return [
        NewsFeedSpec(
            name="Google News 中文 · 孙宇晨最新动态",
            url=f"https://news.google.com/rss/search?q={zh_q1}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
            pre_filtered=True,
        ),
        NewsFeedSpec(
            name="Google News 中文 · 市场观点专题",
            url=f"https://news.google.com/rss/search?q={zh_q2}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
            pre_filtered=True,
        ),
        NewsFeedSpec(
            name="Google News EN · Justin Sun Crypto",
            url=f"https://news.google.com/rss/search?q={en_q1}&hl=en-US&gl=US&ceid=US:en",
            pre_filtered=True,
        ),
        NewsFeedSpec(
            name="PANews",
            url="https://www.panewslab.com/rss.xml",
            pre_filtered=False,
        ),
        NewsFeedSpec(
            name="Cointelegraph",
            url="https://cointelegraph.com/rss",
            pre_filtered=False,
        ),
        NewsFeedSpec(
            name="Decrypt",
            url="https://decrypt.co/feed",
            pre_filtered=False,
        ),
        NewsFeedSpec(
            name="CryptoSlate",
            url="https://cryptoslate.com/feed/",
            pre_filtered=False,
        ),
        NewsFeedSpec(
            name="Bitcoinist",
            url="https://bitcoinist.com/feed/",
            pre_filtered=False,
        ),
        NewsFeedSpec(
            name="CoinDesk",
            url="https://www.coindesk.com/arc/outboundfeeds/rss/",
            pre_filtered=False,
        ),
    ]


class NewsRSSCollector(BaseCollector):
    name = "news_rss"

    def __init__(self, settings, http, feeds: list[NewsFeedSpec] | None = None) -> None:
        super().__init__(settings, http)
        self.feeds = feeds or build_default_news_feeds()

    def collect(self) -> CollectReport:
        report = CollectReport(collector=self.name)
        for feed in self.feeds:
            try:
                xml_text = self.http.get_text(feed.url)
                entries = parse_rss_or_atom(xml_text)
                matched_in_feed = 0
                for entry in entries:
                    title = entry["title"]
                    desc = entry["description"]
                    if not is_justin_sun_related(title, desc):
                        continue

                    # 若为 Google News，优先展示原始媒体名称（如 BlockBeats / PANews / CoinDesk）
                    media_source = entry.get("source") or feed.name
                    clean_title = title
                    if entry.get("source") and clean_title.endswith(f" - {entry['source']}"):
                        clean_title = clean_title[: -(len(entry["source"]) + 3)].strip()

                    content = desc if desc and desc != title else clean_title
                    stmt = Statement(
                        title=clean_title,
                        content=content,
                        url=entry["link"],
                        source_name=media_source,
                        source_type="news",
                        published_at=entry["published"],
                        language=detect_language(f"{clean_title} {content}"),
                        author=entry.get("author") or "Justin Sun / 孙宇晨",
                        raw_meta={"feed": feed.name},
                    )
                    report.items.append(stmt)
                    matched_in_feed += 1

                report.active_channels.append(f"{feed.name} ({matched_in_feed}条)")
            except Exception as exc:
                report.errors.append(f"{feed.name}: {type(exc).__name__}: {exc}")
        return report
