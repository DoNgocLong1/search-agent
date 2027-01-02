"""Fixture PostgreSQL. Đặt TEST_DATABASE_URL trỏ tới database RIÊNG cho test:
các bảng HOT NEWS trong đó bị xóa và tạo lại mỗi lần chạy."""

import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import create_engine

ROOT = Path(__file__).resolve().parents[1]


class Database:
    def __init__(self, url: str):
        self.url = url
        self.alembic = Config(ROOT / "alembic.ini")
        self.alembic.attributes["database_url"] = url

    def run(self, fn, *args, **kwargs):
        """Chạy fn(engine, ...) với engine riêng, vì engine gắn với một event loop."""

        async def go():
            engine = create_engine(self.url)
            try:
                return await fn(engine, *args, **kwargs)
            finally:
                await engine.dispose()

        return asyncio.run(go())

    def query(self, sql: str, **params) -> list[tuple]:
        async def go(engine):
            async with engine.begin() as conn:
                result = await conn.execute(text(sql), params)
                return [tuple(r) for r in result] if result.returns_rows else []

        return self.run(go)


@pytest.fixture(scope="session")
def _migrated() -> Database:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("Chưa đặt TEST_DATABASE_URL")
    database = Database(url)
    command.downgrade(database.alembic, "base")
    command.upgrade(database.alembic, "head")
    return database


@pytest.fixture
def db(_migrated: Database) -> Database:
    _migrated.query("TRUNCATE articles, digests, topics, topic_articles RESTART IDENTITY")
    return _migrated
