"""Kết nối PostgreSQL (SQLAlchemy async)."""

from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import get_settings


def database_url(raw: str | None = None) -> URL:
    raw = get_settings().database_url if raw is None else raw
    if not raw:
        raise RuntimeError("Chưa cấu hình DATABASE_URL trong .env")
    # Cho phép viết postgresql://... như thông lệ, luôn chạy bằng driver asyncpg
    return make_url(raw).set(drivername="postgresql+asyncpg")


def create_engine(raw: str | None = None) -> AsyncEngine:
    return create_async_engine(database_url(raw), pool_pre_ping=True)
