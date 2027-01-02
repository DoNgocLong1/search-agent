"""Thu thập RSS vào bảng articles. Dự phòng, chạy tay khi Claude không tìm được tin.

Chạy: uv run python -m app.jobs.collect_rss
"""

import asyncio
import logging
import sys
from dataclasses import asdict, dataclass

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import get_settings
from app.db import create_engine
from app.news.models import Article
from app.news.rss import ParsedArticle, parse_feed
from app.news.sources import Feed, load_sources

logger = logging.getLogger(__name__)

FEED_TIMEOUT = 10.0  # giây, tính cho cả lượt tải một feed


@dataclass
class FeedResult:
    feed: Feed
    inserted: int = 0
    duplicated: int = 0
    skipped: int = 0
    error: str = ""


async def save_articles(engine: AsyncEngine, articles: list[ParsedArticle]) -> int:
    """Lưu các bài chưa có, trả về số bài mới."""
    if not articles:
        return 0
    stmt = (
        insert(Article)
        .values([asdict(a) for a in articles])
        .on_conflict_do_nothing(index_elements=[Article.canonical_url])
        .returning(Article.id)
    )
    async with engine.begin() as conn:
        return len((await conn.execute(stmt)).all())


async def _collect_one(
    feed: Feed, client: httpx.AsyncClient, engine: AsyncEngine
) -> FeedResult:
    try:
        async with asyncio.timeout(FEED_TIMEOUT):
            resp = await client.get(feed.url)
        resp.raise_for_status()
        articles, skipped = parse_feed(resp.content, feed.source)
        inserted = await save_articles(engine, articles)
    except Exception as e:  # noqa: BLE001 - một nguồn lỗi không được làm hỏng nguồn khác
        logger.error("%s %s lỗi: %s: %s", feed.source, feed.url, type(e).__name__, e)
        return FeedResult(feed, error=type(e).__name__)
    result = FeedResult(feed, inserted, len(articles) - inserted, skipped)
    logger.info(
        "%s %s: mới=%d trùng=%d bỏ=%d",
        feed.source, feed.url, inserted, result.duplicated, skipped,
    )
    return result


async def collect(
    feeds: list[Feed], client: httpx.AsyncClient, engine: AsyncEngine
) -> list[FeedResult]:
    return await asyncio.gather(*(_collect_one(f, client, engine) for f in feeds))


async def run() -> list[FeedResult]:
    engine = create_engine()
    try:
        async with httpx.AsyncClient(
            timeout=FEED_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": get_settings().fetch_user_agent},
        ) as client:
            return await collect(load_sources().feeds, client, engine)
    finally:
        await engine.dispose()


def main() -> int:
    # Console Windows mặc định không in được tiếng Việt khi ghi ra file/pipe
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    results = asyncio.run(run())
    failed = sum(bool(r.error) for r in results)
    logger.info(
        "Xong: mới=%d, feed lỗi=%d/%d",
        sum(r.inserted for r in results), failed, len(results),
    )
    return 1 if failed == len(results) else 0


if __name__ == "__main__":
    sys.exit(main())
