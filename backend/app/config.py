"""All runtime configuration in one place, loaded from environment variables / .env."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # OpenAI
    openai_api_key: str = Field(default="", repr=False)
    openai_router_model: str = "gpt-4o-mini"
    openai_agent_model: str = "gpt-4o"
    openai_vision_model: str = "gpt-4o"
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    openai_timeout_seconds: float = 60.0
    openai_max_retries: int = 3

    # Database
    database_url: str = "postgresql://autoshield:autoshield@localhost:5432/autoshield"
    db_pool_min_size: int = 1
    db_pool_max_size: int = 10

    # LangSmith
    langsmith_tracing: bool = False
    langsmith_project: str = "autoshield-ai"

    # App
    app_env: str = "development"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"
    rate_limit: str = "20/minute"
    max_image_mb: int = 5
    max_message_chars: int = 2000
    request_timeout_seconds: float = 120.0
    upload_dir: str = "./uploads"

    # RAG
    rag_top_k: int = 4
    rag_min_similarity: float = 0.30

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
