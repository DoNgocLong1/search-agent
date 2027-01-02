"""Xác minh link bài báo: mở trang và lấy tiêu đề, ngày đăng từ chính trang đó.

Link do Claude gửi lên không được tin: chỉ nhận trang mở được, thuộc báo cho phép,
tự khai là bài viết và có ngày đăng.
"""

import asyncio
import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.agent.tools.summarize import check_public_url
from app.news.rss import ParsedArticle, canonicalize_url, parse_date, strip_html
from app.news.sources import Sources

PAGE_TIMEOUT = 10.0  # giây, tính cho cả lượt tải một trang
MAX_PAGE_BYTES = 2 * 1024 * 1024
DATE_PUBLISHED_RE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')


class PageError(Exception):
    """Link không dùng được; nội dung lỗi được gửi lại cho Claude."""


class _Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = dict(attrs)
        key = a.get("property") or a.get("name")
        if key and a.get("content"):
            self.values.setdefault(key.lower(), a["content"] or "")


def parse_article_page(html: str, url: str, source: str) -> ParsedArticle:
    parser = _Meta()
    parser.feed(html)
    meta = parser.values
    title = strip_html(meta.get("og:title", ""))
    raw_date = meta.get("article:published_time")
    if not raw_date and (m := DATE_PUBLISHED_RE.search(html)):
        raw_date = m.group(1)
    if meta.get("og:type") != "article" or not title or not raw_date:
        raise PageError("không phải trang bài viết (trang chuyên mục hoặc link sai)")
    try:
        published_at: datetime = parse_date(raw_date)
    except (ValueError, OverflowError) as e:
        raise PageError(f"không đọc được ngày đăng {raw_date!r}") from e
    return ParsedArticle(
        source=source,
        title=title,
        description=strip_html(meta.get("og:description", "")),
        url=url,
        canonical_url=canonicalize_url(url),
        published_at=published_at,
    )


class PageFetcher:
    def __init__(
        self,
        sources: Sources,
        user_agent: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.sources = sources
        self._client = httpx.AsyncClient(
            timeout=PAGE_TIMEOUT,
            follow_redirects=True,
            max_redirects=5,
            headers={"User-Agent": user_agent},
            # Chạy cho cả các request sau chuyển hướng
            event_hooks={"request": [self._check_request]},
            transport=transport,
        )

    async def _check_request(self, request: httpx.Request) -> None:
        if not self.sources.source_of(request.url.host):
            raise PageError(f"tên miền {request.url.host} không nằm trong các báo cho phép")
        try:
            await check_public_url(str(request.url))
        except ValueError as e:
            raise PageError(str(e)) from e

    async def fetch(self, url: str) -> ParsedArticle:
        """Tải và đọc một bài. Link không dùng được sẽ raise PageError."""
        try:
            async with (
                asyncio.timeout(PAGE_TIMEOUT),
                self._client.stream("GET", url) as resp,
            ):
                resp.raise_for_status()
                body = bytearray()
                async for part in resp.aiter_bytes():
                    body += part
                    if len(body) > MAX_PAGE_BYTES:
                        raise PageError("trang lớn hơn 2 MB")
                final_url = str(resp.url)
                encoding = resp.encoding or "utf-8"
        except httpx.HTTPStatusError as e:
            raise PageError(f"trang trả về mã {e.response.status_code}") from e
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as e:
            raise PageError(f"không tải được trang ({type(e).__name__})") from e
        source = self.sources.source_of(urlsplit(final_url).hostname)
        assert source is not None  # đã kiểm tra trong _check_request
        return parse_article_page(
            body.decode(encoding, errors="replace"), final_url, source
        )

    async def aclose(self) -> None:
        await self._client.aclose()
