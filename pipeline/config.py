"""Settings shared by the API, workers and scripts, read from environment variables or .env."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field reads the environment variable of the same name in upper case.

    The values written here are defaults, used only when the variable is not set in
    the environment or .env.
    """

    # A variable set to nothing (LLM_MODEL=) counts as not set, so the default applies
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    # Secrets
    llm_api_key: SecretStr | None = None
    review_demo_password: SecretStr | None = None

    # Set in production
    api_hostname: str | None = None
    cors_allowed_origins: str = "http://localhost:3000"

    # Kafka, database and pipeline
    kafka_bootstrap_servers: str = "localhost:9092"
    database_url: str = "postgresql://complaintflow:complaintflow@localhost:5432/complaintflow"
    max_retry_attempts: int = 3
    retry_delays_seconds: str = "5,30,120"
    replay_rate_per_second: float = 5.0
    log_format: Literal["text", "json"] = "text"

    # Classifier
    classifier_model_dir: str = "models/classifier/v1"
    classifier_repo: str = "hasnainn19/complaintflow-classifier"
    classifier_revision: str = "e6728d025915b0e9b5c0c3fe359fe0f816f8b524"
    confidence_threshold: float = 0.30

    # LLM
    llm_model: str = "gpt-6-luna"

    # Demo site and API limits
    llm_daily_cap: int = 500
    try_it_limit_per_hour: int = 10
    # Demo feed: the seconds between samples are drawn at random between these two, so complaints
    # do not arrive on a fixed beat; and the days its complaints are kept
    feed_min_interval_seconds: float = 15.0
    feed_max_interval_seconds: float = 120.0
    feed_retention_days: int = 7

    @model_validator(mode="after")
    def check_feed_intervals(self) -> Settings:
        if self.feed_min_interval_seconds > self.feed_max_interval_seconds:
            raise ValueError("FEED_MIN_INTERVAL_SECONDS must not be more than FEED_MAX_INTERVAL_SECONDS")

        return self

    @property
    def retry_delays(self) -> list[int]:
        """RETRY_DELAYS_SECONDS as a list, e.g. "5,30,120" -> [5, 30, 120]."""

        return [int(part) for part in self.retry_delays_seconds.split(",") if part.strip()]

    @property
    def cors_origins(self) -> list[str]:
        """CORS_ALLOWED_ORIGINS as a list, e.g. "http://localhost:3000, https://example.com"."""

        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them everywhere."""

    return Settings()
