"""Tool tìm kiếm: Google (Serper) cho web/Facebook/TikTok, YouTube Data API cho YouTube."""

import logging
from functools import lru_cache
from typing import ClassVar

import httpx
from anthropic.types import ToolParam

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

SERPER_URL = "https://google.serper.dev/search"
YOUTUBE_URL = "https://www.googleapis.com/youtube/v3/search"

SITE_FILTERS = {
    "facebook": "site:facebook.com",
    "tiktok": "site:tiktok.com",
    "youtube": "site:youtube.com",
}


class SearchTool:
    name: ClassVar[str] = "search"
    SPEC: ClassVar[ToolParam] = {
        "name": "search",
        "description": (
            "Tìm thông tin trên mạng. Trả về danh sách kết quả gồm id, nền tảng, "
            "tiêu đề, mô tả ngắn và ngày đăng (nếu có).\n"
            "Chọn source theo nhu cầu:\n"
            "- tiktok, facebook: ý kiến, review, trải nghiệm của người dùng, xu hướng.\n"
            "- youtube: video review, hướng dẫn.\n"
            "- web: tin tức, bài báo, trang chính thức.\n"
            "Có thể gọi nhiều lần với nhiều source để có góc nhìn đầy đủ. "
            "Viết query ngắn, dạng từ khóa, cùng ngôn ngữ với câu hỏi."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Từ khóa tìm kiếm"},
                "source": {
                    "type": "string",
                    "enum": ["web", "facebook", "tiktok", "youtube"],
                },
            },
            "required": ["query", "source"],
        },
    }

    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = httpx.AsyncClient(timeout=settings.search_timeout)

    async def run(self, query: str, source: str) -> list[dict]:
        """Trả về [{platform, title, url, snippet, published}]. Lỗi mạng sẽ raise."""
        if source not in ("web", *SITE_FILTERS):
            raise ValueError(f"source không hợp lệ: {source}")
        if source == "youtube" and self.settings.youtube_api_key:
            return await self._youtube(query)
        return await self._serper(query, source)

    async def _serper(self, query: str, source: str) -> list[dict]:
        q = f"{query} {SITE_FILTERS[source]}" if source in SITE_FILTERS else query
        resp = await self._client.post(
            SERPER_URL,
            json={"q": q, "gl": "vn", "hl": "vi", "num": self.settings.top_k},
            headers={"X-API-KEY": self.settings.serper_api_key},
        )
        resp.raise_for_status()
        platform = source.capitalize() if source != "web" else "Web"
        print(f"resp.json(): ${resp.json()}")
        return [
            {
                "platform": platform,
                "title": r.get("title", ""),
                "url": r["link"],
                "snippet": r.get("snippet", ""),
                "published": r.get("date", ""),
            }
            for r in resp.json().get("organic", [])[: self.settings.top_k]
            if r.get("link")
        ]

    async def _youtube(self, query: str) -> list[dict]:
        resp = await self._client.get(
            YOUTUBE_URL,
            params={
                "part": "snippet",
                "type": "video",
                "q": query,
                "maxResults": self.settings.top_k,
                "regionCode": "VN",
                "relevanceLanguage": "vi",
                "key": self.settings.youtube_api_key,
            },
        )
        resp.raise_for_status()
        results = []
        for item in resp.json().get("items", []):
            video_id = item.get("id", {}).get("videoId")
            if not video_id:
                continue
            sn = item.get("snippet", {})
            results.append(
                {
                    "platform": "YouTube",
                    "title": sn.get("title", ""),
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                    "snippet": f"{sn.get('channelTitle', '')}: {sn.get('description', '')}",
                    "published": sn.get("publishedAt", "")[:10],
                }
            )
        return results


@lru_cache
def get_search_tool() -> SearchTool:
    return SearchTool(get_settings())
