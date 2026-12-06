"""核心数据模型定义。"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_fingerprint(title: str, url: str) -> str:
    """根据规范化标题或 URL 生成稳定去重指纹。"""
    norm_title = re.sub(r"\s+", " ", (title or "").strip().lower())
    norm_title = re.sub(r"[^\w\u4e00-\u9fff]+", "", norm_title)
    key = norm_title[:96] if len(norm_title) >= 10 else (url or "").strip().lower()
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


@dataclass
class Statement:
    """一条全网采集到的孙宇晨相关公开言论、推文、新闻或访谈。"""

    title: str
    content: str
    url: str
    source_name: str
    source_type: str  # "news" | "x" | "youtube"
    published_at: str  # ISO-8601 UTC string, e.g. "2026-12-06T08:30:00Z"
    language: str = "zh"  # "zh" | "en" | "mixed"
    author: str = "Justin Sun / 孙宇晨"
    raw_meta: dict[str, Any] = field(default_factory=dict)
    fingerprint: str = ""
    collected_at: str = field(default_factory=utc_now_iso)
    id: int | None = None

    def __post_init__(self) -> None:
        self.title = re.sub(r"\s+", " ", (self.title or "")).strip()
        self.content = re.sub(r"\s+", " ", (self.content or "")).strip()
        if not self.fingerprint:
            self.fingerprint = make_fingerprint(self.title, self.url)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AnalysisResult:
    """单条言论的情绪、标的、叙事与市场提示分析结果。"""

    statement_id: int
    engine: str  # "rule" | "llm" | "hybrid"
    sentiment_label: str  # "bullish" | "bearish" | "neutral" | "hype" | "defensive"
    sentiment_score: int  # 0 (极度悲观/避险) ~ 100 (极度看多/亢奋)
    speech_type: str  # "市场预判" | "生态发布" | "热点造势" | "回应辟谣" | "宏观观点" | "人物访谈"
    assets: list[str] = field(default_factory=list)  # 如 ["BTC", "TRX", "ETH", "HTX"]
    narratives: list[str] = field(default_factory=list)  # 如 ["稳定币", "Meme", "AI", "RWA"]
    summary: str = ""
    market_hint: str = ""
    confidence: float = 0.65
    analyzed_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MarketAssetQuote:
    symbol: str
    price_usd: float
    change_24h_pct: float
    source: str
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MarketBrief:
    """全局聚合市场研判简报（综合近期多条言论生成）。"""

    generated_at: str
    engine: str
    pulse_score: int  # 0~100 综合孙宇晨市场热度/乐观度指数
    pulse_regime: str  # 如 "积极看多 / 叙事密集"、"中性观察"、"辟谣防御"
    total_analyzed: int
    recent_24h_count: int
    recent_7d_count: int
    top_assets: list[dict[str, Any]]
    top_narratives: list[dict[str, Any]]
    headline_takeaway: str
    bullish_signals: list[str]
    risk_warnings: list[str]
    contrarian_note: str
    market_quotes: list[dict[str, Any]] = field(default_factory=list)
    backtest: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
