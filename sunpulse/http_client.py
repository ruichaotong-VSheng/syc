"""健壮 HTTP 与 HTML/XML 辅助客户端。

- 零强制第三方依赖：默认使用标准库 urllib + 自动尊重 HTTP_PROXY / HTTPS_PROXY。
- 可选增强：若环境安装了 scrapling，提供统一的 CSS 解析接口。
"""

from __future__ import annotations

import gzip
import json
import ssl
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
    "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate",
}


class HttpClient:
    def __init__(self, timeout: int = 12, retries: int = 1) -> None:
        self.timeout = timeout
        self.retries = retries
        self._ssl_ctx = ssl.create_default_context()

    def get_bytes(self, url: str, headers: dict[str, str] | None = None) -> bytes:
        merged_headers = {**DEFAULT_HEADERS, **(headers or {})}
        last_err: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                req = urllib.request.Request(url, headers=merged_headers, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout, context=self._ssl_ctx) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                        raw = gzip.decompress(raw)
                    return raw
            except (urllib.error.URLError, TimeoutError, OSError, ssl.SSLError) as exc:
                last_err = exc
                if attempt < self.retries:
                    time.sleep(0.6 * (attempt + 1))
        assert last_err is not None
        raise last_err

    def get_text(self, url: str, headers: dict[str, str] | None = None) -> str:
        raw = self.get_bytes(url, headers=headers)
        for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def get_json(self, url: str, headers: dict[str, str] | None = None) -> Any:
        text = self.get_text(url, headers=headers)
        return json.loads(text)

    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> Any:
        merged_headers = {
            **DEFAULT_HEADERS,
            "Content-Type": "application/json",
            **(headers or {}),
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=merged_headers, method="POST")
        with urllib.request.urlopen(
            req, timeout=timeout or max(self.timeout, 30), context=self._ssl_ctx
        ) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
