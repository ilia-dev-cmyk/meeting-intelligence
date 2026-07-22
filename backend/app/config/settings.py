"""Application configuration (12-factor, env-driven)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- App ---
    app_name: str = "Meeting Intelligence Platform"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] | str = ["*"]

    # --- Security ---
    secret_key: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # --- Database ---
    database_url: str | None = None
    postgres_user: str = "meetings"
    postgres_password: str = "meetings"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "meetings"

    # --- Redis / Celery ---
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None

    # --- Object storage (S3 / MinIO) ---
    s3_endpoint_url: str | None = None  # e.g. http://minio:9000 (None => real AWS S3)
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin123"
    s3_bucket: str = "meetings"
    s3_region: str = "us-east-1"

    # --- AI providers ---
    # "auto" resolves to the OpenAI-backed provider when an API key is present,
    # otherwise to an offline deterministic provider (great for dev/tests).
    llm_provider: str = "auto"  # openai | stub | auto
    whisper_provider: str = "auto"  # openai | faster-whisper | stub | auto
    embedding_provider: str = "auto"  # openai | hash | auto
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    whisper_model: str = "whisper-1"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536

    # --- Pipeline tuning ---
    chunk_max_chars: int = 1200
    chunk_overlap_chars: int = 150
    rag_top_k: int = 6
    embedding_batch_size: int = 64

    # --- Uploads ---
    max_upload_size_mb: int = 512
    allowed_extensions: set[str] = {
        "mp3", "wav", "m4a", "ogg", "flac", "aac",
        "mp4", "mkv", "mov", "webm", "pdf",
    }

    # --- Observability ---
    log_level: str = "INFO"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v):
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_size_mb * 1024 * 1024)

    def resolve_llm_provider(self) -> str:
        if self.llm_provider == "auto":
            return "openai" if self.openai_api_key else "stub"
        return self.llm_provider

    def resolve_whisper_provider(self) -> str:
        if self.whisper_provider == "auto":
            return "openai" if self.openai_api_key else "stub"
        return self.whisper_provider

    def resolve_embedding_provider(self) -> str:
        if self.embedding_provider == "auto":
            return "openai" if self.openai_api_key else "hash"
        return self.embedding_provider


@lru_cache
def get_settings() -> Settings:
    return Settings()
