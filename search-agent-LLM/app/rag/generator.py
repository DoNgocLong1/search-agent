"""Agent trả lời: Claude tự gọi tool search, code đánh số nguồn và gắn link thật."""

import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import anthropic
import httpx
from anthropic.types import (
    Message,
    MessageParam,
    ToolChoiceParam,
    ToolResultBlockParam,
    ToolUseBlock,
)

from app.agent.tools.search import SearchTool
from app.agent.tools.summarize import SummarizeTool
from app.llm.client import LLMClient

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"

# Trường gửi cho model; không gửi url để model không tự chép/bịa link
MODEL_FIELDS = ("id", "platform", "title", "snippet", "published")

PLATFORM_LABELS = {
    "web": "web",
    "facebook": "Facebook",
    "tiktok": "tiktok",
    "youtube": "Youtube",
}


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def cited_ids(answer: str) -> set[int]:
    return {int(n) for n in re.findall(r"\[(\d+)\]", answer)}


def invalid_citations(answer: str, n_sources: int) -> list[int]:
    """Trả về các số trích dẫn [n] không khớp với nguồn nào."""
    return sorted(n for n in cited_ids(answer) if not 1 <= n <= n_sources)


class Sources:
    """Đánh số nguồn toàn cục trong một lượt hỏi, gộp link trùng giữa các lần tìm."""

    def __init__(self):
        self.items: list[dict] = []
        self._ids: dict[str, int] = {}

    def add(self, results: list[dict]) -> list[dict]:
        out = []
        for r in results:
            if r["url"] not in self._ids:
                self.items.append(r)
                self._ids[r["url"]] = len(self.items)
            out.append({"id": self._ids[r["url"]], **r})
        return out

    def cited(self, answer: str) -> list[dict]:
        return [
            {"id": n, **self.items[n - 1]}
            for n in sorted(cited_ids(answer))
            if 1 <= n <= len(self.items)
        ]


@dataclass(frozen=True)
class SearchStatus:
    tool: str
    text: str


def describe_tool(tool_name: str, args: dict, sources: Sources) -> str:
    if tool_name == "search":
        where = PLATFORM_LABELS.get(str(args.get("source")), "web")
        return f"Đang tìm trên {where}: “{args.get('query', '')}”"
    if tool_name == "summarize":
        url, source_id = args.get("url"), args.get("id")
        if isinstance(source_id, int) and 1 <= source_id <= len(sources.items):
            url = sources.items[source_id]["url"]
        host = urlsplit(str(url or "")).hostname or "trang web"
        return f"Đang đọc {host.removeprefix('www.')}"
    return "Đang xử lý…"


def format_sources(cited: list[dict]) -> str:
    if not cited:
        return ""
    lines = [f"[{s['id']}] {s['platform']} - {s['title']} - {s['url']}" for s in cited]
    return "\n\nNguồn:\n" + "\n".join(lines)


class Generator:
    def __init__(
        self,
        llm: LLMClient,
        search: SearchTool,
        max_steps: int = 5,
        prompt_name: str = "answer_v5",
        summarizer: SummarizeTool | None = None,
    ):
        self.llm = llm
        self.search = search
        self.summarizer = summarizer
        self.max_steps = max_steps
        self.system = load_prompt(prompt_name)
        self.tools = [SearchTool.SPEC] + ([SummarizeTool.SPEC] if summarizer else [])

    def _tool_choice(self, step: int) -> ToolChoiceParam:
        # Vòng cuối cấm gọi tool để model trả lời bằng những gì đã tìm được
        return {"type": "none"} if step == self.max_steps - 1 else {"type": "auto"}

    async def _search(self, args: dict, sources: Sources) -> str:
        query, source = args.get("query"), args.get("source")
        if not isinstance(query, str) or not isinstance(source, str):
            raise TypeError("Cần query và source dạng chuỗi")
        found = sources.add(await self.search.run(query, source))
        if not found:
            return "Không có kết quả."
        return json.dumps(
            [{k: r[k] for k in MODEL_FIELDS} for r in found], ensure_ascii=False
        )

    async def _summarize(self, args: dict, sources: Sources) -> str:
        if self.summarizer is None:
            raise ValueError("Tool summarize chưa được bật")
        source_id, url = args.get("id"), args.get("url")
        if isinstance(source_id, int) and 1 <= source_id <= len(sources.items):
            url = sources.items[source_id - 1]["url"]
        elif not isinstance(url, str) or not url:
            raise ValueError("Cần id của kết quả search hoặc url")
        focus, length = args.get("focus", ""), args.get("length", "medium")
        if not isinstance(focus, str) or not isinstance(length, str):
            raise TypeError("focus và length phải là chuỗi")
        result = await self.summarizer.run(url=url, focus=focus, length=length)
        # Link người dùng đưa cũng được đánh số để model trích dẫn được
        new = {
            "platform": "Web",
            "title": result["title"] or url,
            "url": url,
            "snippet": "",
            "published": "",
        }
        (src,) = sources.add([new])
        src = {"id": src["id"], **sources.items[src["id"] - 1]}
        return json.dumps(
            {"id": src["id"], "title": src["title"], "summary": result["summary"]},
            ensure_ascii=False,
        )

    async def _run_tools(
        self, msg: Message, sources: Sources
    ) -> list[ToolResultBlockParam]:
        handlers = {"search": self._search, "summarize": self._summarize}
        results: list[ToolResultBlockParam] = []
        for block in msg.content:
            if block.type != "tool_use":
                continue
            try:
                handler = handlers.get(block.name)
                if handler is None:
                    raise ValueError(f"Không có tool {block.name}")
                # block.input là dict[str, object] → mỗi handler tự kiểm tra kiểu
                content = await handler(dict(block.input), sources)
            except (TypeError, ValueError, httpx.HTTPError, anthropic.APIError) as e:
                logger.warning(
                    "Tool %s lỗi: %s", block.name, block.input, exc_info=True
                )
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": f"Lỗi khi chạy tool {block.name}: {e}",
                        "is_error": True,
                    }
                )
                continue
            results.append(
                {"type": "tool_result", "tool_use_id": block.id, "content": content}
            )
        return results

    async def _run_tool(
        self, block: ToolUseBlock, sources: Sources
    ) -> ToolResultBlockParam:
        handlers = {"search": self._search, "summarize": self._summarize}
        try:
            handler = handlers.get(block.name)
            if handler is None:
                raise ValueError(f"Không có tool {block.name}")
            # block.input là dict[str, object] → mỗi handler tự kiểm tra kiểu
            content = await handler(dict(block.input), sources)
        except (TypeError, ValueError, httpx.HTTPError, anthropic.APIError) as e:
            logger.warning("Tool %s lỗi: %s", block.name, block.input, exc_info=True)
            return {
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": f"Lỗi khi chạy tool {block.name}: {e}",
                "is_error": True,
            }

        return {"type": "tool_result", "tool_use_id": block.id, "content": content}

    async def _stream_answer(
        self, question: str, history: list[MessageParam], sources: Sources
    ) -> AsyncIterator[str | SearchStatus]:
        messages: list[MessageParam] = [
            *history,
            {"role": "user", "content": question},
        ]
        for step in range(self.max_steps):
            async with self.llm.stream(
                system=self.system,
                messages=messages,
                tools=self.tools,
                tool_choice=self._tool_choice(step),
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
            if final.stop_reason != "tool_use":
                return
            messages.append({"role": "assistant", "content": final.content})
            results: list[ToolResultBlockParam] = []
            for block in final.content:
                if block.type != "tool_use":
                    continue
                yield SearchStatus(
                    block.name, describe_tool(block.name, dict(block.input), sources)
                )
                results.append(await self._run_tool(block, sources))
            messages.append({"role": "user", "content": results})
            yield SearchStatus("answer", "Đang tổng hợp câu trả lời")

    async def stream(
        self, question: str, history: list[MessageParam]
    ) -> AsyncIterator[str | SearchStatus]:
        """Stream câu trả lời, cuối cùng nối danh sách các nguồn đã trích."""
        sources = Sources()
        answer = ""
        async for text in self._stream_answer(question, history, sources):
            if isinstance(text, str):
                answer += text
            yield text
        if footer := format_sources(sources.cited(answer)):
            yield footer

    async def answer(
        self, question: str, history: list[MessageParam]
    ) -> tuple[str, list[dict]]:
        """Không stream: trả (câu trả lời, các nguồn đã trích)."""
        sources = Sources()
        parts = [
            t
            async for t in self._stream_answer(question, history, sources)
            if isinstance(t, str)
        ]
        answer = "".join(parts)
        return answer, sources.cited(answer)
