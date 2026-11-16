"""Settings shared by the API, workers and scripts, read from environment variables or .env."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field reads the environment variable of the same name in upper case."""

    # A variable set to nothing (LLM_MODEL=) counts as not set, so the default applies
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    # Kafka, database and pipeline
    kafka_bootstrap_servers: str = "localhost:9092"
    database_url: str = "postgresql://complaintflow:complaintflow@localhost:5432/complaintflow"
    baseline_model_dir: str = "models/baseline/v1"
    baseline_confidence_threshold: float = 0.80
    max_retry_attempts: int = 3
    retry_delays_seconds: str = "5,30,120"
    replay_rate_per_second: float = 5.0
    log_format: Literal["text", "json"] = "text"

    # LLM, embeddings and cache
    redis_url: str = "redis://localhost:6379/0"
    llm_provider: str = "anthropic"
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_price_input_per_mtok: float | None = None
    llm_price_output_per_mtok: float | None = None
    llm_confidence_threshold: float = 0.60
    embedding_model: str | None = None
    embedding_dim: int | None = None
    few_shot_k: int = 5

    # Demo site and API limits
    llm_daily_cap: int = 500
    try_it_limit_per_hour: int = 10
    review_demo_password: SecretStr | None = None
    cors_allowed_origins: str = "http://localhost:3000"

    @property
    def retry_delays(self) -> list[int]:
        """RETRY_DELAYS_SECONDS as a list, e.g. "5,30,120" -> [5, 30, 120]."""

        return [int(part) for part in self.retry_delays_seconds.split(",") if part.strip()]


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them everywhere."""

    return Settings()
