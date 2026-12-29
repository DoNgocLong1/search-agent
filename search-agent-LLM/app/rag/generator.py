"""Agent trả lời: Claude tự gọi tool search, code đánh số nguồn và gắn link thật."""

import json
import logging
import re
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
from anthropic.types import (
    Message,
    MessageParam,
    ToolChoiceParam,
    ToolResultBlockParam,
)

from app.agent.tools.search import SearchTool
from app.llm.client import LLMClient

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"

# Trường gửi cho model; không gửi url để model không tự chép/bịa link
MODEL_FIELDS = ("id", "platform", "title", "snippet", "published")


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
        prompt_name: str = "answer_v4",
    ):
        self.llm = llm
        self.search = search
        self.max_steps = max_steps
        self.system = load_prompt(prompt_name)

    def _tool_choice(self, step: int) -> ToolChoiceParam:
        # Vòng cuối cấm gọi tool để model trả lời bằng những gì đã tìm được
        return {"type": "none"} if step == self.max_steps - 1 else {"type": "auto"}

    async def _run_tools(
        self, msg: Message, sources: Sources
    ) -> list[ToolResultBlockParam]:
        results: list[ToolResultBlockParam] = []
        for block in msg.content:
            if block.type != "tool_use":
                continue
            try:
                # block.input là dict[str, object] → kiểm tra kiểu trước khi gọi
                query, source = block.input.get("query"), block.input.get("source")
                if not isinstance(query, str) or not isinstance(source, str):
                    raise TypeError("Cần query và source dạng chuỗi")
                found = sources.add(await self.search.run(query, source))
            except (TypeError, ValueError, httpx.HTTPError) as e:
                logger.warning("Tool search lỗi: %s", block.input, exc_info=True)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": f"Lỗi tìm kiếm: {e}",
                        "is_error": True,
                    }
                )
                continue
            content = (
                json.dumps(
                    [{k: r[k] for k in MODEL_FIELDS} for r in found],
                    ensure_ascii=False,
                )
                if found
                else "Không có kết quả."
            )
            results.append(
                {"type": "tool_result", "tool_use_id": block.id, "content": content}
            )
        return results

    async def _stream_answer(
        self, question: str, history: list[MessageParam], sources: Sources
    ) -> AsyncIterator[str]:
        messages: list[MessageParam] = [
            *history,
            {"role": "user", "content": question},
        ]
        for step in range(self.max_steps):
            async with self.llm.stream(
                system=self.system,
                messages=messages,
                tools=[SearchTool.SPEC],
                tool_choice=self._tool_choice(step),
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
            if final.stop_reason != "tool_use":
                return
            messages.append({"role": "assistant", "content": final.content})
            messages.append(
                {"role": "user", "content": await self._run_tools(final, sources)}
            )

    async def stream(
        self, question: str, history: list[MessageParam]
    ) -> AsyncIterator[str]:
        """Stream câu trả lời, cuối cùng nối danh sách các nguồn đã trích."""
        sources = Sources()
        answer = ""
        async for text in self._stream_answer(question, history, sources):
            answer += text
            yield text
        if footer := format_sources(sources.cited(answer)):
            yield footer

    async def answer(
        self, question: str, history: list[MessageParam]
    ) -> tuple[str, list[dict]]:
        """Không stream: trả (câu trả lời, các nguồn đã trích)."""
        sources = Sources()
        parts = [t async for t in self._stream_answer(question, history, sources)]
        answer = "".join(parts)
        return answer, sources.cited(answer)
