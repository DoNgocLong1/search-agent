"""Tool tóm tắt: tải nội dung trang web từ link rồi nhờ Claude tóm tắt."""

import asyncio
import ipaddress
import logging
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

import httpx
from anthropic.types import ToolParam

from app.config import Settings, get_settings
from app.llm.client import LLMClient

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).resolve().parents[3] / "prompts" / "summarize_v1.md"
LENGTHS = ("short", "medium", "long")
# Thẻ không chứa nội dung chính của trang
SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "nav", "footer", "form",
             "aside", "iframe"}
BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
              "article", "section", "blockquote", "pre"}
# Vùng chứa thân bài, theo thứ tự ưu tiên; ngắn hơn MIN_BODY_CHARS coi như không tìm thấy
BODY_KINDS = ("articleBody", "article", "main")
MIN_BODY_CHARS = 300


class _Region:
    """Một thẻ ứng viên thân bài; đếm độ sâu theo tên thẻ để biết khi nào đóng."""

    def __init__(self, kind: str, tag: str):
        self.kind, self.tag, self.depth = kind, tag, 1
        self.parts: list[str] = []


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.description = ""
        self.parts: list[str] = []
        self.regions: list[_Region] = []
        self._open: list[_Region] = []
        self._skip = 0
        self._in_title = False

    def _emit(self, text: str) -> None:
        self.parts.append(text)
        for region in self._open:
            region.parts.append(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key in ("og:description", "description") and not self.description:
                self.description = attrs.get("content") or ""
            return
        for region in self._open:
            if region.tag == tag:
                region.depth += 1
        kind = "articleBody" if attrs.get("itemprop") == "articleBody" else tag
        if kind in BODY_KINDS and not self._skip:
            region = _Region(kind, tag)
            self._open.append(region)
            self.regions.append(region)
        if tag in SKIP_TAGS:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in BLOCK_TAGS:
            self._emit("\n")

    def handle_endtag(self, tag):
        for region in self._open:
            if region.tag == tag:
                region.depth -= 1
        self._open = [r for r in self._open if r.depth > 0]
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in BLOCK_TAGS:
            self._emit("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self._emit(data)


def _clean(parts: list[str]) -> str:
    lines = (" ".join(line.split()) for line in "".join(parts).splitlines())
    return "\n".join(line for line in lines if line)


def html_to_text(html: str) -> tuple[str, str]:
    """Trả về (tiêu đề, nội dung chữ) của trang HTML, ưu tiên phần thân bài."""
    parser = _TextExtractor()
    parser.feed(html)
    for kind in BODY_KINDS:
        best = max(
            (_clean(r.parts) for r in parser.regions if r.kind == kind),
            key=len,
            default="",
        )
        if len(best) >= MIN_BODY_CHARS:
            text = best
            break
    else:
        # Không thấy thân bài (vd. trang dựng bằng JS) → lấy chữ cả trang
        text = _clean(parser.parts)
    description = " ".join(parser.description.split())
    if description and description[:80] not in text:
        text = f"{description}\n{text}"
    return " ".join(parser.title.split()), text


async def check_public_url(url: str) -> None:
    """Chặn SSRF: chỉ cho http(s) tới địa chỉ public. Không hợp lệ sẽ raise ValueError."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"URL không hợp lệ: {url}")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(parts.hostname, None)
    except OSError as e:
        raise ValueError(f"Không phân giải được tên miền: {parts.hostname}") from e
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError(f"Không cho phép truy cập địa chỉ nội bộ: {parts.hostname}")


async def _check_request(request: httpx.Request) -> None:
    # Chạy cho cả các request redirect, tránh bị chuyển hướng vào mạng nội bộ
    await check_public_url(str(request.url))


class SummarizeTool:
    name: ClassVar[str] = "summarize"
    SPEC: ClassVar[ToolParam] = {
        "name": "summarize",
        "description": (
            "Đọc toàn bộ nội dung một trang web rồi tóm tắt. Dùng khi snippet của "
            "kết quả search quá ngắn để trả lời, hoặc khi người dùng đưa link và "
            "muốn biết nội dung. Truyền id của kết quả search, hoặc url người dùng "
            "đưa. Trả về id nguồn, tiêu đề và bản tóm tắt."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "description": "id của kết quả search"},
                "url": {"type": "string", "description": "Link người dùng đưa"},
                "focus": {
                    "type": "string",
                    "description": "Trọng tâm cần tóm tắt, liên quan câu hỏi (tùy chọn)",
                },
                "length": {"type": "string", "enum": list(LENGTHS)},
            },
        },
    }

    def __init__(self, llm: LLMClient, settings: Settings):
        self.llm = llm
        self.max_chars = settings.summarize_max_chars
        self.max_tokens = settings.summarize_max_tokens
        self.system = PROMPT_PATH.read_text(encoding="utf-8")
        self._client = httpx.AsyncClient(
            timeout=settings.search_timeout,
            follow_redirects=True,
            max_redirects=5,
            headers={"User-Agent": settings.fetch_user_agent},
            event_hooks={"request": [_check_request]},
        )

    async def fetch(self, url: str) -> tuple[str, str]:
        """Tải trang, trả về (tiêu đề, nội dung chữ). Lỗi mạng/URL sẽ raise."""
        resp = await self._client.get(url)
        resp.raise_for_status()
        ctype = resp.headers.get("content-type", "")
        if "html" in ctype:
            return html_to_text(resp.text)
        if ctype.startswith("text/"):
            return "", resp.text
        raise ValueError(f"Không hỗ trợ tóm tắt nội dung dạng {ctype or 'không rõ'}")

    async def summarize(
        self, text: str, focus: str = "", length: str = "medium"
    ) -> str:
        if length not in LENGTHS:
            raise ValueError(f"length không hợp lệ: {length}")
        text = text.strip()
        if not text:
            raise ValueError("Không có nội dung để tóm tắt")
        if len(text) > self.max_chars:
            logger.info("Cắt văn bản từ %d xuống %d ký tự", len(text), self.max_chars)
            text = text[: self.max_chars]
        request = f"Độ dài: {length}"
        if focus.strip():
            request += f"\nTrọng tâm: {focus.strip()}"
        resp = await self.llm.create(
            system=self.system,
            messages=[
                {
                    "role": "user",
                    "content": f"<document>\n{text}\n</document>\n\n{request}",
                }
            ],
            max_tokens=self.max_tokens,
        )
        return "".join(b.text for b in resp.content if b.type == "text").strip()

    async def run(self, url: str, focus: str = "", length: str = "medium") -> dict:
        """Tải url rồi tóm tắt. Trả về {title, url, summary}."""
        title, text = await self.fetch(url)
        summary = await self.summarize(text, focus, length)
        return {"title": title, "url": url, "summary": summary}


@lru_cache
def get_summarize_tool() -> SummarizeTool:
    settings = get_settings()
    return SummarizeTool(LLMClient(settings), settings)
