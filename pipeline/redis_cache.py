"""The LLM answer cache and the daily LLM call counter, both kept in Redis."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import datetime, timezone

import redis
from pydantic import ValidationError

from pipeline.config import Settings, get_settings
from pipeline.schemas import LLMClassification

CACHE_SECONDS = 30 * 24 * 60 * 60
# Kept a day longer than needed so a count read just after midnight still exists
COUNTER_SECONDS = 2 * 24 * 60 * 60


def make_redis(settings: Settings | None = None) -> redis.Redis:
    settings = settings or get_settings()

    return redis.Redis.from_url(settings.redis_url, decode_responses=True)


def cache_key(model: str, narrative: str) -> str:
    """The model plus a hash of the trimmed, lower-cased text, so a different model never reuses an answer."""

    digest = hashlib.sha256(narrative.strip().lower().encode()).hexdigest()

    return f"llm_answer:{model}:{digest}"


def today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


class AnswerCache:
    """Validated LLM answers, so the same complaint text is never paid for twice."""

    def __init__(self, client: redis.Redis):
        self.client = client

    def get(self, model: str, narrative: str, allowed_issues: dict[str, list[str]]) -> LLMClassification | None:
        """A previously saved answer, or None. An answer no longer valid for the allowed lists counts as missing."""

        text = self.client.get(cache_key(model, narrative))
        if text is None:
            return None

        try:
            return LLMClassification.model_validate_json(text, context={"allowed_issues": allowed_issues})
        except ValidationError:
            return None

    def save(self, model: str, narrative: str, answer: LLMClassification) -> None:
        self.client.set(cache_key(model, narrative), answer.model_dump_json(), ex=CACHE_SECONDS)


class DailyCallCounter:
    """Counts LLM calls per day (UTC), for the daily cap."""

    def __init__(self, client: redis.Redis, today: Callable[[], str] = today_utc):
        self.client = client
        self.today = today

    def count(self) -> int:
        return int(self.client.get(self.key()) or 0)

    def add_call(self) -> None:
        key = self.key()

        self.client.incr(key)
        self.client.expire(key, COUNTER_SECONDS)

    def key(self) -> str:
        return f"llm_calls:{self.today()}"
