"""全网多源采集器导出。"""

from sunpulse.collectors.base import BaseCollector, CollectReport
from sunpulse.collectors.market import MarketSnapshotCollector
from sunpulse.collectors.news_rss import NewsRSSCollector
from sunpulse.collectors.twitter_x import TwitterXCollector
from sunpulse.collectors.youtube import YouTubeInterviewCollector

__all__ = [
    "BaseCollector",
    "CollectReport",
    "NewsRSSCollector",
    "TwitterXCollector",
    "YouTubeInterviewCollector",
    "MarketSnapshotCollector",
]
