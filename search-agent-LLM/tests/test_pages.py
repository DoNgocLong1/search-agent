import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from app.news import pages
from app.news.pages import PageError, PageFetcher, parse_article_page
from app.news.sources import Sources

SOURCES = Sources(domains={"vnexpress": "vnexpress.net", "dantri": "dantri.com.vn"}, feeds=[])
ARTICLE = """<html><head><meta property="og:type" content="article">
<meta property="og:title" content="Giá xăng tăng &amp; giảm">
<meta property="og:description" content="Mô tả <b>ngắn</b>">{date}</head></html>"""
META_DATE = '<meta property="article:published_time" content="2027-01-02T09:21:00+07:00">'
LD_DATE = '<script type="application/ld+json">{"datePublished": "2027-01-02T09:21:00+07:00"}</script>'


@pytest.mark.parametrize("date", [META_DATE, LD_DATE])
def test_parse_article_page(date):
    a = parse_article_page(ARTICLE.replace("{date}", date), "https://vnexpress.net/a.html#x", "vnexpress")
    assert (a.title, a.description) == ("Giá xăng tăng & giảm", "Mô tả ngắn")
    assert a.canonical_url == "https://vnexpress.net/a.html"
    assert a.published_at == datetime(2027, 1, 2, 2, 21, tzinfo=UTC)


@pytest.mark.parametrize(
    "html",
    [
        ARTICLE.replace("{date}", ""),  # trang chuyên mục của Dân trí tự khai là article
        ARTICLE.replace("{date}", META_DATE).replace('"article"', '"website"'),
        ARTICLE.replace("{date}", META_DATE).replace("2027-01-02T09:21:00+07:00", "hôm qua"),
        "",
    ],
)
def test_parse_rejects_non_articles(html):
    with pytest.raises(PageError):
        parse_article_page(html, "https://vnexpress.net/a", "vnexpress")


def fetch(monkeypatch, url: str, handler):
    async def no_dns(url):
        return None

    monkeypatch.setattr(pages, "check_public_url", no_dns)

    async def go():
        fetcher = PageFetcher(SOURCES, "test", httpx.MockTransport(handler))
        try:
            return await fetcher.fetch(url)
        finally:
            await fetcher.aclose()

    return asyncio.run(go())


def test_fetch_follows_redirect_within_allowed_domains(monkeypatch):
    def handler(request):
        if request.url.path == "/cu":
            return httpx.Response(301, headers={"location": "/moi"})
        return httpx.Response(200, text=ARTICLE.replace("{date}", META_DATE))

    a = fetch(monkeypatch, "https://m.vnexpress.net/cu", handler)
    assert (a.source, a.url) == ("vnexpress", "https://m.vnexpress.net/moi")


@pytest.mark.parametrize(
    ("url", "handler", "message"),
    [
        ("https://evil.com/a", lambda r: httpx.Response(200), "không nằm trong"),
        ("https://evilvnexpress.net/a", lambda r: httpx.Response(200), "không nằm trong"),
        ("https://vnexpress.net/a", lambda r: httpx.Response(302, headers={"location": "http://169.254.169.254/"}), "không nằm trong"),
        ("https://vnexpress.net/a", lambda r: httpx.Response(404), "404"),
        ("https://vnexpress.net/a", lambda r: httpx.Response(200, content=b"x" * (2 * 1024 * 1024 + 1)), "2 MB"),
    ],
)
def test_fetch_rejects_unusable_links(monkeypatch, url, handler, message):
    with pytest.raises(PageError, match=message):
        fetch(monkeypatch, url, handler)


def test_fetch_blocks_allowed_domain_resolving_to_internal_address():
    sources = Sources(domains={"noibo": "localhost"}, feeds=[])

    async def go():
        await PageFetcher(sources, "test", httpx.MockTransport(lambda r: httpx.Response(200))).fetch("http://localhost/a")

    with pytest.raises(PageError, match="nội bộ"):
        asyncio.run(go())
