from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.news.rss import canonicalize_url, parse_date, parse_feed
from app.news.sources import load_sources

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 31, 15, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://VnExpress.net/Bai-1.html#box", "https://vnexpress.net/Bai-1.html"),
        ("https://a.vn/x?utm_source=rss&UTM_Medium=x&fbclid=1&gclid=2", "https://a.vn/x"),
        ("https://a.vn/x?b=2&utm_campaign=z&a=%C3%A1", "https://a.vn/x?b=2&a=%C3%A1"),
    ],
)
def test_canonicalize_url(url, expected):
    assert canonicalize_url(url) == expected


@pytest.mark.parametrize("url", ["", "/bai.html", "javascript:alert(1)", "ftp://a.vn/x"])
def test_canonicalize_url_rejects_non_http(url):
    with pytest.raises(ValueError):
        canonicalize_url(url)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Thu, 31 Dec 2026 22:14:00 +0700", datetime(2026, 12, 31, 15, 14, tzinfo=UTC)),
        ("Thu, 31 Dec 26 22:14:00 +0700", datetime(2026, 12, 31, 15, 14, tzinfo=UTC)),
        ("Thu, 31 Dec 2026 15:14:00 GMT", datetime(2026, 12, 31, 15, 14, tzinfo=UTC)),
        # Không ghi múi giờ → giờ Việt Nam
        ("12/31/2026 8:20:00\u202fPM", datetime(2026, 12, 31, 13, 20, tzinfo=UTC)),
        ("1/2/2027 12:05:00 AM", datetime(2027, 1, 1, 17, 5, tzinfo=UTC)),
        ("2026-12-31T22:14:00", datetime(2026, 12, 31, 15, 14, tzinfo=UTC)),
    ],
)
def test_parse_date_returns_utc(raw, expected):
    assert parse_date(raw) == expected


def test_parse_feed_cleans_and_skips_incomplete_items():
    articles, skipped = parse_feed((FIXTURES / "rss_mixed.xml").read_bytes(), "bao", NOW)
    assert skipped == 5
    assert [a.title for a in articles] == ["Bài một & hai", "Năm hai chữ số", "Trùng bài một"]
    first = articles[0]
    assert first.description == "Mô tả ngắn."
    assert first.url == "https://BAO.vn/1.html?utm_source=rss&id=5#top"
    assert first.canonical_url == articles[2].canonical_url == "https://bao.vn/1.html?id=5"
    assert articles[1].description == ""


def test_parse_feed_reads_tuoitre_dates():
    articles, skipped = parse_feed((FIXTURES / "rss_tuoitre.xml").read_bytes(), "tuoitre", NOW)
    assert skipped == 0
    assert articles[0].published_at == datetime(2026, 12, 31, 13, 20, tzinfo=UTC)


def test_parse_feed_rejects_html_page():
    with pytest.raises(ValueError):
        parse_feed(b"<html><body>Bao tri</body></html>", "bao", NOW)


def test_sources_config_is_valid():
    sources = load_sources()
    assert {f.source for f in sources.feeds} == set(sources.domains)
