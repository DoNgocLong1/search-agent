from app.rag.pipeline import get_pipeline
from pydantic import BaseModel, Field


class SendReqest(BaseModel):
    question: str = Field(description="Câu hỏi", max_length=1000)


class AnswerResponse(BaseModel):
    content: str = Field(description="Câu trả lời")
    source: str = Field(description="Nguồn")


def parse_llm_chat_output(text: str) -> AnswerResponse:
    text = text.strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return AnswerResponse.model_validate_json(text)


async def sendQuestion(question: str) -> AnswerResponse:
    answer, cited = await get_pipeline().answer(question)
    return AnswerResponse(
        content=answer,
        source="\n".join(f"[{s['id']}] {s['title']} - {s['url']}" for s in cited),
    )
