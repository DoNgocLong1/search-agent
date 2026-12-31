"""Workflow: che PII → agent tự tìm kiếm (tool search) → trả lời kèm nguồn."""

from collections.abc import AsyncIterator
from functools import lru_cache

from anthropic.types import MessageParam

from app.agent.tools.search import get_search_tool
from app.agent.tools.summarize import get_summarize_tool
from app.config import get_settings
from app.llm.client import LLMClient
from app.rag.generator import Generator, SearchStatus
from app.safety.pii import mask_pii


class Pipeline:
    def __init__(self, generator: Generator):
        self.generator = generator

    async def stream(
        self, question: str, history: list[MessageParam]
    ) -> AsyncIterator[str | SearchStatus]:
        async for text in self.generator.stream(mask_pii(question), history):
            yield text

    async def answer(
        self, question: str, history: list[MessageParam] | None = None
    ) -> tuple[str, list[dict]]:
        return await self.generator.answer(mask_pii(question), history or [])


@lru_cache
def get_pipeline() -> Pipeline:
    settings = get_settings()
    return Pipeline(
        Generator(
            LLMClient(settings),
            get_search_tool(),
            settings.max_agent_steps,
            summarizer=get_summarize_tool(),
        )
    )
