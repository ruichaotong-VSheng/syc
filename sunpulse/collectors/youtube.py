"""YouTube 访谈 / AMA / 公开演讲与字幕采集器。

采集策略：
1. 订阅指定 YouTube 频道官方 Atom RSS（默认 TRON DAO 官方频道），筛选孙宇晨相关视频。
2. 通过 Google News 索引检索 YouTube 视频、公开访谈、AMA 与播客（中/英文）。
3. 若识别到 YouTube video_id 且环境安装了 youtube-transcript-api，自动拉取字幕并摘要注入正文。
"""

from __future__ import annotations

import re
import urllib.parse

from sunpulse.collectors.base import (
    BaseCollector,
    CollectReport,
    detect_language,
    is_justin_sun_related,
    parse_rss_or_atom,
)
from sunpulse.models import Statement

YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/live/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})"
)


def extract_youtube_video_id(url: str) -> str | None:
    m = YOUTUBE_ID_RE.search(url or "")
    return m.group(1) if m else None


def fetch_youtube_transcript(video_id: str, max_chars: int = 1800) -> str:
    """可选字幕提取：若安装了 youtube-transcript-api，提取中/英文字幕文本。"""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return ""

    try:
        api = YouTubeTranscriptApi()
        if hasattr(api, "fetch"):
            fetched = api.fetch(video_id, languages=["zh-Hans", "zh-Hant", "zh", "en"])
            text = " ".join(getattr(snippet, "text", "") for snippet in fetched)
        else:
            rows = YouTubeTranscriptApi.get_transcript(
                video_id, languages=["zh-Hans", "zh-Hant", "zh", "en"]
            )
            text = " ".join(r.get("text", "") for r in rows)
        cleaned = re.sub(r"\s+", " ", text).strip()
        return cleaned[:max_chars]
    except Exception:
        return ""


class YouTubeInterviewCollector(BaseCollector):
    name = "youtube_interview"

    def collect(self) -> CollectReport:
        report = CollectReport(collector=self.name)

        # 1. 官方 YouTube 频道 Atom RSS
        for cid in self.settings.youtube_channel_ids:
            feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
            try:
                xml_text = self.http.get_text(feed_url)
                entries = parse_rss_or_atom(xml_text)
                count = 0
                for e in entries:
                    title = e["title"]
                    desc = e["description"]
                    if not is_justin_sun_related(title, desc):
                        continue
                    vid = e.get("video_id") or extract_youtube_video_id(e["link"])
                    transcript = ""
                    if vid and self.settings.youtube_fetch_transcript:
                        transcript = fetch_youtube_transcript(vid)

                    full_content = desc
                    if transcript:
                        full_content = f"[视频字幕节选] {transcript}\n\n{desc}".strip()

                    report.items.append(
                        Statement(
                            title=title,
                            content=full_content or title,
                            url=e["link"],
                            source_name=f"YouTube · {e.get('author') or 'TRON DAO'}",
                            source_type="youtube",
                            published_at=e["published"],
                            language=detect_language(f"{title} {full_content}"),
                            author=e.get("author") or "Justin Sun / 孙宇晨",
                            raw_meta={
                                "channel_id": cid,
                                "video_id": vid or "",
                                "has_transcript": bool(transcript),
                            },
                        )
                    )
                    count += 1
                report.active_channels.append(f"YouTube 频道 {cid[:8]}… ({count}条)")
            except Exception as exc:
                report.errors.append(f"YouTube RSS ({cid[:8]}): {type(exc).__name__}")

        # 2. 全网访谈 / AMA / 播客 / YouTube 视频专题索引
        queries = [
            (
                "访谈/AMA 中文专题",
                urllib.parse.quote("孙宇晨 (访谈 OR 采访 OR 专访 OR 对话 OR 演讲 OR AMA OR 播客)"),
                "zh-CN",
                "CN",
                "CN:zh-Hans",
            ),
            (
                "YouTube & Interviews EN",
                urllib.parse.quote(
                    '"Justin Sun" (interview OR AMA OR podcast OR keynote OR YouTube OR fireside)'
                ),
                "en-US",
                "US",
                "US:en",
            ),
        ]
        for label, q, hl, gl, ceid in queries:
            url = f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"
            try:
                xml_text = self.http.get_text(url)
                entries = parse_rss_or_atom(xml_text)
                count = 0
                for e in entries[:15]:
                    title = e["title"]
                    desc = e["description"]
                    if not is_justin_sun_related(title, desc):
                        continue
                    src = e.get("source") or "访谈/视频"
                    clean_title = title
                    if e.get("source") and clean_title.endswith(f" - {e['source']}"):
                        clean_title = clean_title[: -(len(e["source"]) + 3)].strip()

                    vid = extract_youtube_video_id(e["link"])
                    transcript = ""
                    if vid and self.settings.youtube_fetch_transcript:
                        transcript = fetch_youtube_transcript(vid)

                    content = desc if desc and desc != title else clean_title
                    if transcript:
                        content = f"[视频字幕节选] {transcript}\n\n{content}"

                    report.items.append(
                        Statement(
                            title=clean_title,
                            content=content,
                            url=e["link"],
                            source_name=f"访谈/视频 · {src}",
                            source_type="youtube",
                            published_at=e["published"],
                            language=detect_language(f"{clean_title} {content}"),
                            author="Justin Sun / 孙宇晨",
                            raw_meta={
                                "adapter": "interview_index",
                                "video_id": vid or "",
                                "has_transcript": bool(transcript),
                            },
                        )
                    )
                    count += 1
                report.active_channels.append(f"{label} ({count}条)")
            except Exception as exc:
                report.errors.append(f"{label}: {type(exc).__name__}")

        return report
