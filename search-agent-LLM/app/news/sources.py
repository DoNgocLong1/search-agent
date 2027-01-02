"""Cấu hình các báo của HOT NEWS (config/sources.yaml)."""

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

SOURCES_PATH = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"


class Feed(BaseModel):
    source: str
    url: str


class Sources(BaseModel):
    domains: dict[str, str]  # source → tên miền
    feeds: list[Feed]

    def source_of(self, host: str | None) -> str | None:
        """Tên báo của host (kể cả tên miền con), None nếu không được phép."""
        host = (host or "").lower()
        for source, domain in self.domains.items():
            if host == domain or host.endswith(f".{domain}"):
                return source
        return None


@lru_cache
def load_sources() -> Sources:
    return Sources.model_validate(
        yaml.safe_load(SOURCES_PATH.read_text(encoding="utf-8"))
    )
