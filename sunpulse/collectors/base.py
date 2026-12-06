"""全网采集器公共基类、RSS/Atom 解析器、时间标准化与孙宇晨相关度过滤。"""

from __future__ import annotations

import email.utils
import html
import re
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sunpulse.config import Settings
from sunpulse.http_client import HttpClient
from sunpulse.models import Statement, utc_now_iso

try:
    from scrapling.parser import Selector as ScraplingSelector
except ImportError:
    ScraplingSelector = None

# 孙宇晨高置信度关键词（用于过滤通用加密媒体 RSS）
JUSTIN_SUN_PATTERNS = [
    re.compile(r"孙宇晨", re.IGNORECASE),
    re.compile(r"孙哥(?!(?:悟空))", re.IGNORECASE),
    re.compile(r"\bjustin\s+sun\b", re.IGNORECASE),
    re.compile(r"@?justinsuntron", re.IGNORECASE),
    re.compile(r"\bh\.?e\.?\s+justin\s+sun\b", re.IGNORECASE),
]

HTML_TAG_RE = re.compile(r"<[^>]+>")


def strip_html(raw: str) -> str:
    """清理 HTML 标签，优先利用 Scrapling Selector，降级为正则+unescape。"""
    if not raw:
        return ""
    if ScraplingSelector is not None and ("<" in raw and ">" in raw):
        try:
            sel = ScraplingSelector(raw)
            text = " ".join(sel.get_all_text().split())
            if text:
                return html.unescape(text)
        except Exception:
            pass
    cleaned = HTML_TAG_RE.sub(" ", raw)
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def detect_language(text: str) -> str:
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_count = len(re.findall(r"[A-Za-z]", text))
    if cjk_count >= 6 and latin_count >= 20:
        return "mixed"
    if cjk_count >= 4:
        return "zh"
    return "en"


def is_justin_sun_related(title: str, content: str = "") -> bool:
    combined = f"{title}\n{content}"
    return any(p.search(combined) for p in JUSTIN_SUN_PATTERNS)


def parse_datetime_to_utc_iso(raw: str | None) -> str:
    """将 RSS RFC-2822 / ISO-8601 时间统一标准化为 UTC ISO-8601 字符串。"""
    if not raw:
        return utc_now_iso()
    text = raw.strip()
    # 1. RFC 2822 (e.g., "Sun, 06 Dec 2026 08:12:00 GMT")
    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        pass

    # 2. ISO-8601
    try:
        normalized = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        pass

    # 3. 常见日期格式兜底
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text[:19], fmt).replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            continue
    return utc_now_iso()


def parse_rss_or_atom(xml_text: str) -> list[dict[str, Any]]:
    """通用零依赖 RSS 2.0 / Atom XML 解析器。"""
    entries: list[dict[str, Any]] = []
    if not xml_text or "<" not in xml_text:
        return entries

    # 去除非法控制字符避免 ElementTree 报错
    safe_xml = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_text.strip())
    root = ET.fromstring(safe_xml)

    def _local_name(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    root_name = _local_name(root.tag)

    # Atom Feed
    if root_name == "feed":
        for entry in root:
            if _local_name(entry.tag) != "entry":
                continue
            title = ""
            link = ""
            summary = ""
            published = ""
            author = ""
            video_id = ""
            for child in entry:
                cname = _local_name(child.tag)
                if cname == "title" and child.text:
                    title = child.text.strip()
                elif cname == "link":
                    href = child.attrib.get("href", "")
                    if href and (not link or child.attrib.get("rel", "alternate") == "alternate"):
                        link = href
                elif cname in ("summary", "content") and child.text:
                    if len(child.text) > len(summary):
                        summary = child.text
                elif cname in ("published", "updated") and child.text and not published:
                    published = child.text.strip()
                elif cname == "author":
                    for sub in child:
                        if _local_name(sub.tag) == "name" and sub.text:
                            author = sub.text.strip()
                elif cname == "videoid" and child.text:
                    video_id = child.text.strip()
                elif cname == "group":
                    for sub in child:
                        if _local_name(sub.tag) == "description" and sub.text and not summary:
                            summary = sub.text
            if title and link:
                entries.append(
                    {
                        "title": strip_html(title),
                        "link": link.strip(),
                        "description": strip_html(summary),
                        "published": parse_datetime_to_utc_iso(published),
                        "author": author,
                        "source": "",
                        "video_id": video_id,
                    }
                )
        return entries

    # RSS 2.0 / RDF
    items = root.findall(".//item")
    if not items:
        items = [el for el in root.iter() if _local_name(el.tag) == "item"]

    for item in items:
        title = ""
        link = ""
        desc = ""
        pub_date = ""
        source_tag = ""
        author = ""
        for child in item:
            cname = _local_name(child.tag)
            text = (child.text or "").strip()
            if cname == "title" and text:
                title = text
            elif cname == "link" and text:
                link = text
            elif cname in ("description", "encoded", "summary") and text:
                if len(text) > len(desc):
                    desc = text
            elif cname in ("pubdate", "date", "published", "updated") and text and not pub_date:
                pub_date = text
            elif cname == "source" and text:
                source_tag = text
            elif cname in ("author", "creator") and text and not author:
                author = text
        if title and link:
            entries.append(
                {
                    "title": strip_html(title),
                    "link": link.strip(),
                    "description": strip_html(desc),
                    "published": parse_datetime_to_utc_iso(pub_date),
                    "author": author,
                    "source": source_tag,
                }
            )
    return entries


@dataclass
class CollectReport:
    collector: str
    items: list[Statement] = field(default_factory=list)
    active_channels: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class BaseCollector(ABC):
    name: str = "base"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http

    @abstractmethod
    def collect(self) -> CollectReport:
        raise NotImplementedError
