"""Đọc RSS thành bài báo đã chuẩn hóa. Không gọi mạng, không chạm database."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import feedparser

logger = logging.getLogger(__name__)

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
TRACKING_PARAMS = {"fbclid", "gclid"}
# Bài đề ngày quá xa trong tương lai sẽ luôn đứng đầu danh sách nên bị bỏ
MAX_FUTURE = timedelta(hours=1)


@dataclass(frozen=True)
class ParsedArticle:
    source: str
    title: str
    description: str
    url: str
    canonical_url: str
    published_at: datetime  # UTC


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.parts.append(" ")

    def handle_endtag(self, tag):
        self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def strip_html(text: str) -> str:
    parser = _TextOnly()
    parser.feed(text)
    parser.close()
    # PostgreSQL không lưu được ký tự NUL
    return " ".join("".join(parser.parts).replace("\x00", "").split())


def _is_tracking(param: str) -> bool:
    name = param.split("=", 1)[0].lower()
    return name.startswith("utm_") or name in TRACKING_PARAMS


def canonicalize_url(url: str) -> str:
    """Bỏ fragment và tham số theo dõi, host về chữ thường. URL sai sẽ raise ValueError."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"URL không hợp lệ: {url}")
    query = "&".join(p for p in parts.query.split("&") if p and not _is_tracking(p))
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, query, ""))


def parse_date(raw: str) -> datetime:
    """Đọc ngày đăng, trả về UTC. Ngày không ghi múi giờ được hiểu là giờ Việt Nam."""
    raw = " ".join(raw.split())  # gồm cả khoảng trắng U+202F của Tuổi Trẻ
    try:
        # Tuổi Trẻ: "12/31/2026 8:20:00 PM" (tháng/ngày/năm)
        value = datetime.strptime(raw, "%m/%d/%Y %I:%M:%S %p")
    except ValueError:
        try:
            value = parsedate_to_datetime(raw)
        except ValueError:
            value = datetime.fromisoformat(raw)
    if value.tzinfo is None:
        value = value.replace(tzinfo=VN_TZ)
    return value.astimezone(UTC)


def parse_feed(
    content: bytes, source: str, now: datetime | None = None
) -> tuple[list[ParsedArticle], int]:
    """Trả về (các bài hợp lệ, số bài bị bỏ). Không phải RSS sẽ raise ValueError."""
    now = now or datetime.now(UTC)
    entries = feedparser.parse(content).entries
    if not entries:
        raise ValueError("Nội dung không phải RSS hoặc không có bài nào")
    articles, skipped = [], 0
    for entry in entries:
        title = strip_html(entry.get("title", ""))
        url = entry.get("link", "").strip()
        try:
            canonical_url = canonicalize_url(url)
            published_at = parse_date(entry.get("published", ""))
        except (ValueError, OverflowError) as e:
            logger.debug("%s: bỏ bài %r: %s", source, title, e)
            skipped += 1
            continue
        if not title or published_at > now + MAX_FUTURE:
            skipped += 1
            continue
        articles.append(
            ParsedArticle(
                source=source,
                title=title,
                description=strip_html(entry.get("summary", "")),
                url=url,
                canonical_url=canonical_url,
                published_at=published_at,
            )
        )
    return articles, skipped
