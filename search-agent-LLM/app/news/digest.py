"""Nghiệp vụ của agent biên tập: xem tin đã đăng, thêm bài, lưu bản tin."""

import asyncio
import re
import uuid
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.news.models import Article, Digest, Topic, TopicArticle
from app.news.pages import PageError, PageFetcher
from app.news.rss import MAX_FUTURE, VN_TZ, canonicalize_url

MAX_AGE = timedelta(hours=48)  # cho cả bài báo và sự kiện được tiếp nối
MAX_TOPICS = 10
MIN_SOURCES = 2
MAX_DESCRIPTION = 200
MAX_PARALLEL_PAGES = 5

LINK_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
CITATION_RE = re.compile(r"\[(\d+)\]")

ArticleId = Annotated[int, Field(ge=1, le=2**63 - 1)]


class TopicInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=5, max_length=120)
    summary: str = Field(min_length=20, max_length=600)
    category: str = Field(min_length=2, max_length=50)
    article_ids: list[ArticleId] = Field(
        min_length=2, max_length=8, description="id do add_articles trả về"
    )
    explanation: str | None = Field(
        default=None,
        min_length=100,
        max_length=4000,
        description="Giải thích chủ đề, trích dẫn [1], [2] theo thứ tự trong article_ids",
    )
    continues_topic_id: ArticleId | None = Field(
        default=None, description="topic_id cũ nếu là cùng một sự kiện"
    )


class DigestError(Exception):
    """Bản tin không hợp lệ. Liệt kê mọi lỗi để Claude sửa trong một lần."""

    def __init__(self, problems: list[str]):
        super().__init__("Chưa lưu bản tin. Cần sửa:\n- " + "\n- ".join(problems))
        self.problems = problems


def vn_today(now: datetime) -> str:
    return now.astimezone(VN_TZ).date().isoformat()


def _vn_time(value: datetime) -> str:
    return value.astimezone(VN_TZ).isoformat(timespec="minutes")


async def _article_ids(
    conn: AsyncConnection, topic_ids: list[int]
) -> dict[int, list[int]]:
    """article_ids của từng tin, theo thứ tự trích dẫn."""
    rows = await conn.execute(
        select(TopicArticle.topic_id, TopicArticle.article_id)
        .where(TopicArticle.topic_id.in_(topic_ids))
        .order_by(TopicArticle.topic_id, TopicArticle.position)
    )
    out: dict[int, list[int]] = {}
    for topic_id, article_id in rows:
        out.setdefault(topic_id, []).append(article_id)
    return out


async def get_recent_topics(engine: AsyncEngine, now: datetime | None = None) -> dict:
    """Các sự kiện đã đăng trong 48 giờ, mỗi sự kiện lấy tin mới nhất."""
    now = now or datetime.now(UTC)
    async with engine.connect() as conn:
        latest = (
            select(Topic, Digest.created_at)
            .join(Digest, Digest.id == Topic.digest_id)
            .where(Digest.created_at >= now - MAX_AGE)
            .ext(distinct_on(Topic.event_id))
            .order_by(Topic.event_id, Digest.created_at.desc(), Topic.id.desc())
        )
        rows = (await conn.execute(latest)).all()
        ids = await _article_ids(conn, [r.id for r in rows])
    rows = sorted(rows, key=lambda r: (-r.created_at.timestamp(), r.rank))
    return {
        "now": _vn_time(now),
        "run_date": vn_today(now),
        "topics": [
            {
                "topic_id": r.id,
                "title": r.title,
                "summary": r.summary,
                "category": r.category,
                "article_ids": ids.get(r.id, []),
                "has_explanation": r.explanation is not None,
                "posted_at": _vn_time(r.created_at),
            }
            for r in rows
        ],
    }


def _check_age(published_at: datetime, now: datetime) -> None:
    if published_at < now - MAX_AGE:
        raise PageError(f"bài đăng lúc {_vn_time(published_at)}, cũ hơn 48 giờ")
    if published_at > now + MAX_FUTURE:
        raise PageError(f"ngày đăng {_vn_time(published_at)} nằm trong tương lai")


async def _find_article(engine: AsyncEngine, canonical_url: str):
    async with engine.connect() as conn:
        return (
            await conn.execute(
                select(Article.__table__).where(Article.canonical_url == canonical_url)
            )
        ).one_or_none()


async def _add_article(
    engine: AsyncEngine, fetcher: PageFetcher, url: str, now: datetime
) -> dict:
    try:
        try:
            canonical_url = canonicalize_url(url)
        except ValueError as e:
            raise PageError("URL không hợp lệ") from e
        row = await _find_article(engine, canonical_url)
        if row is None:
            article = await fetcher.fetch(canonical_url)
            _check_age(article.published_at, now)
            async with engine.begin() as conn:
                await conn.execute(
                    pg_insert(Article)
                    .values(asdict(article))
                    .on_conflict_do_nothing(index_elements=[Article.canonical_url])
                )
            row = await _find_article(engine, article.canonical_url)
            assert row is not None
        _check_age(row.published_at, now)
    except PageError as e:
        return {"url": url, "error": str(e)}
    return {
        "url": url,
        "id": row.id,
        "source": row.source,
        "title": row.title,
        "description": row.description[:MAX_DESCRIPTION],
        "published_at": _vn_time(row.published_at),
    }


async def add_articles(
    engine: AsyncEngine,
    fetcher: PageFetcher,
    urls: list[str],
    now: datetime | None = None,
) -> list[dict]:
    """Xác minh và lưu từng link. Link hỏng trả về error, không ảnh hưởng link khác."""
    now = now or datetime.now(UTC)
    limit = asyncio.Semaphore(MAX_PARALLEL_PAGES)

    async def one(url: str) -> dict:
        async with limit:
            return await _add_article(engine, fetcher, url, now)

    return list(await asyncio.gather(*(one(u) for u in dict.fromkeys(urls))))


def _check_text(topic: TopicInput, label: str) -> list[str]:
    problems = [
        f"{label}: {name} không được chứa link, hệ thống tự gắn link nguồn"
        for name in ("title", "summary", "category", "explanation")
        if LINK_RE.search(getattr(topic, name) or "")
    ]
    if topic.explanation is not None:
        cited = {int(n) for n in CITATION_RE.findall(topic.explanation)}
        n = len(topic.article_ids)
        if not cited:
            problems.append(f"{label}: explanation cần trích dẫn nguồn dạng [1], [2]")
        elif bad := sorted(c for c in cited if not 1 <= c <= n):
            problems.append(f"{label}: trích dẫn {bad} không tồn tại, chỉ có [1] đến [{n}]")
    return problems


def _check_articles(
    topic: TopicInput, label: str, articles: dict, now: datetime
) -> list[str]:
    ids = topic.article_ids
    problems = []
    if repeated := sorted(i for i, n in Counter(ids).items() if n > 1):
        problems.append(f"{label}: article_id bị lặp: {repeated}")
    if missing := sorted({i for i in ids if i not in articles}):
        problems.append(f"{label}: article_id không tồn tại: {missing}")
    found = {i: articles[i] for i in ids if i in articles}
    if old := sorted(i for i, a in found.items() if a.published_at < now - MAX_AGE):
        problems.append(f"{label}: bài cũ hơn 48 giờ: {old}")
    sources = {a.source for a in found.values()}
    if not missing and len(sources) < MIN_SOURCES:
        problems.append(
            f"{label}: các bài chỉ thuộc {sorted(sources)}, cần ít nhất {MIN_SOURCES} nguồn"
        )
    return problems


async def save_hot_topics(
    engine: AsyncEngine,
    run_date: str,
    topics: list[TopicInput],
    now: datetime | None = None,
) -> dict:
    """Lưu một bản tin mới trong một transaction. Có lỗi nào cũng từ chối cả lượt."""
    now = now or datetime.now(UTC)
    problems = []
    if not 1 <= len(topics) <= MAX_TOPICS:
        problems.append(f"Cần 1 đến {MAX_TOPICS} tin, đang có {len(topics)}")
    if run_date != vn_today(now):
        problems.append(f"run_date phải là {vn_today(now)}, đang là {run_date!r}")

    async with engine.begin() as conn:
        rows = await conn.execute(
            select(Article.id, Article.source, Article.published_at).where(
                Article.id.in_({i for t in topics for i in t.article_ids})
            )
        )
        articles = {r.id: r for r in rows}
        rows = await conn.execute(
            select(Topic.id, Topic.event_id, Topic.explanation)
            .join(Digest, Digest.id == Topic.digest_id)
            .where(
                Topic.id.in_({t.continues_topic_id for t in topics} - {None}),
                Digest.created_at >= now - MAX_AGE,
            )
        )
        previous = {r.id: r for r in rows}

        article_owner: dict[int, int] = {}
        event_owner: dict[uuid.UUID, int] = {}
        for rank, topic in enumerate(topics, 1):
            label = f"Tin {rank} ({topic.title!r})"
            problems += _check_text(topic, label)
            problems += _check_articles(topic, label, articles, now)
            for i in dict.fromkeys(topic.article_ids):
                if (owner := article_owner.setdefault(i, rank)) != rank:
                    problems.append(f"{label}: bài {i} đã dùng cho tin {owner}")
            if topic.continues_topic_id is None:
                continue
            old = previous.get(topic.continues_topic_id)
            if old is None:
                problems.append(
                    f"{label}: continues_topic_id {topic.continues_topic_id} "
                    "không tồn tại hoặc cũ hơn 48 giờ"
                )
            elif (owner := event_owner.setdefault(old.event_id, rank)) != rank:
                problems.append(f"{label}: tiếp nối cùng một sự kiện với tin {owner}")
        if problems:
            raise DigestError(problems)

        old_ids = await _article_ids(conn, list(previous))
        digest_id = await conn.scalar(
            insert(Digest)
            .values(run_date=now.astimezone(VN_TZ).date(), created_at=now)
            .returning(Digest.id)
        )
        for rank, topic in enumerate(topics, 1):
            old = previous.get(topic.continues_topic_id or 0)
            ids, explanation = topic.article_ids, topic.explanation
            if (
                explanation is None
                and old is not None
                and old.explanation
                and set(old_ids[old.id]) == set(ids)
            ):
                # Chép cả thứ tự bài để các số [1], [2] vẫn trỏ đúng nguồn
                ids, explanation = old_ids[old.id], old.explanation
            topic_id = await conn.scalar(
                insert(Topic)
                .values(
                    digest_id=digest_id,
                    event_id=old.event_id if old else uuid.uuid4(),
                    rank=rank,
                    title=topic.title,
                    summary=topic.summary,
                    category=topic.category,
                    explanation=explanation,
                )
                .returning(Topic.id)
            )
            await conn.execute(
                insert(TopicArticle),
                [
                    {"topic_id": topic_id, "article_id": a, "position": p}
                    for p, a in enumerate(ids, 1)
                ],
            )
    return {"digest_id": digest_id, "topics": len(topics)}
