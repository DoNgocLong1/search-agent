"""Cấu hình đọc từ .env (pydantic-settings)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM
    anthropic_api_key: str = ""
    model: str = "claude-haiku-5-5"
    max_tokens: int = 2048
    llm_timeout: float = 60.0
    llm_max_retries: int = 3

    # Vector DB
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "search_data"
    embedding_model: str = "BAAI/bge-m3"
    top_k: int = 5

    # PostgreSQL (HOT NEWS)
    database_url: str = ""

    # Web search
    serper_api_key: str = ""
    youtube_api_key: str = ""  # để trống = tìm YouTube qua Serper (site:youtube.com)
    search_timeout: float = 15.0

    # Tóm tắt văn bản
    summarize_max_chars: int = 50_000  # văn bản dài hơn sẽ bị cắt trước khi gửi LLM
    summarize_max_tokens: int = 4096
    # Một số trang (vd. Wikipedia) chặn User-Agent không có thông tin liên hệ
    fetch_user_agent: str = "ai-search-agent/0.1"

    # Agent
    max_agent_steps: int = 5

    # Observability (để trống = tắt)
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"


@lru_cache
def get_settings() -> Settings:
    return Settings()
