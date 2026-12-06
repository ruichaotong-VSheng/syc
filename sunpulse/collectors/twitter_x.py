"""X (Twitter) @justinsuntron 采集器（多级可插拔适配器）。

按以下优先级自动尝试，确保在有/无 API Key 及不同网络环境下均能稳定采集：
1. X Official API v2（需配置 X_BEARER_TOKEN）
2. RSSHub 路由（/twitter/user/{username}）
3. Nitter RSS 镜像（/{username}/rss）
4. Google News X/推文实时引用索引（免认证全网稳定兜底，捕捉孙宇晨在 X 上的重要发推与转述）
"""

from __future__ import annotations

import urllib.parse

from sunpulse.collectors.base import (
    BaseCollector,
    CollectReport,
    detect_language,
    is_justin_sun_related,
    parse_datetime_to_utc_iso,
    parse_rss_or_atom,
)
from sunpulse.models import Statement


class TwitterXCollector(BaseCollector):
    name = "twitter_x"

    def collect(self) -> CollectReport:
        report = CollectReport(collector=self.name)
        username = self.settings.x_username
        direct_success = False

        # 1. X Official API v2
        if self.settings.x_bearer_token:
            try:
                items = self._collect_via_official_api(username)
                if items:
                    report.items.extend(items)
                    report.active_channels.append(f"X API v2 @{username} ({len(items)}条)")
                    direct_success = True
            except Exception as exc:
                report.errors.append(f"X API v2: {type(exc).__name__}: {exc}")

        # 2. RSSHub 适配器
        if not direct_success:
            for base in self.settings.rsshub_base_urls:
                url = f"{base.rstrip('/')}/twitter/user/{username}"
                try:
                    xml_text = self.http.get_text(url)
                    entries = parse_rss_or_atom(xml_text)
                    if entries:
                        for e in entries[:30]:
                            text = e["description"] or e["title"]
                            report.items.append(
                                Statement(
                                    title=e["title"][:160],
                                    content=text,
                                    url=e["link"],
                                    source_name=f"X @{username} (RSSHub)",
                                    source_type="x",
                                    published_at=e["published"],
                                    language=detect_language(text),
                                    author=f"@{username}",
                                    raw_meta={"adapter": "rsshub", "instance": base},
                                )
                            )
                        report.active_channels.append(f"RSSHub @{username} ({len(entries[:30])}条)")
                        direct_success = True
                        break
                except Exception as exc:
                    report.errors.append(f"RSSHub ({base}): {type(exc).__name__}")

        # 3. Nitter RSS 镜像适配器
        if not direct_success:
            for base in self.settings.nitter_base_urls:
                url = f"{base.rstrip('/')}/{username}/rss"
                try:
                    xml_text = self.http.get_text(url)
                    entries = parse_rss_or_atom(xml_text)
                    if entries:
                        for e in entries[:30]:
                            text = e["description"] or e["title"]
                            report.items.append(
                                Statement(
                                    title=e["title"][:160],
                                    content=text,
                                    url=e["link"],
                                    source_name=f"X @{username} (Nitter)",
                                    source_type="x",
                                    published_at=e["published"],
                                    language=detect_language(text),
                                    author=f"@{username}",
                                    raw_meta={"adapter": "nitter", "instance": base},
                                )
                            )
                        report.active_channels.append(f"Nitter @{username} ({len(entries[:30])}条)")
                        direct_success = True
                        break
                except Exception as exc:
                    report.errors.append(f"Nitter ({base}): {type(exc).__name__}")

        # 4. Google News X/推文实时引用索引（始终作为补充/兜底，免认证极稳定）
        self._collect_via_x_index(username, report)
        return report

    def _collect_via_official_api(self, username: str) -> list[Statement]:
        headers = {"Authorization": f"Bearer {self.settings.x_bearer_token}"}
        user_resp = self.http.get_json(
            f"https://api.twitter.com/2/users/by/username/{username}",
            headers=headers,
        )
        user_id = user_resp["data"]["id"]
        tweets_resp = self.http.get_json(
            f"https://api.twitter.com/2/users/{user_id}/tweets"
            "?max_results=25&tweet.fields=created_at,public_metrics,lang&exclude=retweets",
            headers=headers,
        )
        items: list[Statement] = []
        for tw in tweets_resp.get("data", []):
            text = tw.get("text", "").strip()
            if not text:
                continue
            tid = tw["id"]
            items.append(
                Statement(
                    title=text[:140] + ("..." if len(text) > 140 else ""),
                    content=text,
                    url=f"https://x.com/{username}/status/{tid}",
                    source_name=f"X @{username}",
                    source_type="x",
                    published_at=parse_datetime_to_utc_iso(tw.get("created_at")),
                    language=detect_language(text),
                    author=f"@{username}",
                    raw_meta={
                        "adapter": "x_api_v2",
                        "tweet_id": tid,
                        "metrics": tw.get("public_metrics", {}),
                    },
                )
            )
        return items

    def _collect_via_x_index(self, username: str, report: CollectReport) -> None:
        queries = [
            (
                "X 推文中文追踪",
                urllib.parse.quote('孙宇晨 ("发文" OR "发推" OR "X平台" OR "推特" OR "表示")'),
                "zh-CN",
                "CN",
                "CN:zh-Hans",
            ),
            (
                "X Posts EN Tracker",
                urllib.parse.quote(
                    f'("Justin Sun" AND (tweeted OR "posted on X" OR "X post" OR "{username}"))'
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
                for e in entries[:20]:
                    title = e["title"]
                    desc = e["description"]
                    if not is_justin_sun_related(title, desc):
                        continue
                    src = e.get("source") or "X 引用报道"
                    clean_title = title
                    if e.get("source") and clean_title.endswith(f" - {e['source']}"):
                        clean_title = clean_title[: -(len(e["source"]) + 3)].strip()
                    report.items.append(
                        Statement(
                            title=clean_title,
                            content=desc if desc and desc != title else clean_title,
                            url=e["link"],
                            source_name=f"X · {src}",
                            source_type="x",
                            published_at=e["published"],
                            language=detect_language(f"{clean_title} {desc}"),
                            author=f"@{username}",
                            raw_meta={"adapter": "x_index", "query": label},
                        )
                    )
                    count += 1
                report.active_channels.append(f"{label} ({count}条)")
            except Exception as exc:
                report.errors.append(f"{label}: {type(exc).__name__}")
