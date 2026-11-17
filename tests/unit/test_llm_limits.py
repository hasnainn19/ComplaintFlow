"""Unit tests for pipeline/llm_limits.py, with a dictionary in place of Redis."""

from __future__ import annotations

from pipeline.llm_limits import CACHE_SECONDS, COUNTER_SECONDS, LLMLimits, cache_key
from pipeline.schemas import LLMClassification

ALLOWED_ISSUES = {"Credit card": ["Fees or interest"]}


class FakeRedis:
    """Just enough of Redis for these tests: values plus the expiry each key was given."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.expiry: dict[str, int] = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value
        self.expiry[key] = ex

    def incr(self, key):
        self.values[key] = str(int(self.values.get(key, 0)) + 1)

    def expire(self, key, seconds):
        self.expiry[key] = seconds


def make_answer(**overrides) -> LLMClassification:
    fields = {
        "product": "Credit card",
        "issue": "Fees or interest",
        "urgency": "medium",
        "urgency_reason": "A fee was charged, but no money is at immediate risk.",
        "summary": "The customer was charged a late fee.",
        "confidence": 0.85,
    }
    fields.update(overrides)

    return LLMClassification.model_validate(fields, context={"allowed_issues": ALLOWED_ISSUES})


def make_limits(today: str = "2026-11-17") -> tuple[LLMLimits, FakeRedis]:
    fake = FakeRedis()

    return LLMLimits(fake, today=lambda: today), fake


def test_cache_key_ignores_case_and_surrounding_spaces():
    assert cache_key("gpt-6-luna", "  My Card was CHARGED twice ") == cache_key("gpt-6-luna", "my card was charged twice")


def test_cache_key_differs_by_model():
    assert cache_key("gpt-6-luna", "text") != cache_key("gpt-5-mini", "text")


def test_saved_answer_is_found_again_for_30_days():
    limits, fake = make_limits()

    limits.save_answer("gpt-6-luna", "My card was charged twice.", make_answer())

    assert limits.cached_answer("gpt-6-luna", "my card was charged twice.", ALLOWED_ISSUES) == make_answer()
    assert list(fake.expiry.values()) == [CACHE_SECONDS]


def test_missing_answer_is_none():
    limits, _ = make_limits()

    assert limits.cached_answer("gpt-6-luna", "never seen", ALLOWED_ISSUES) is None


def test_cached_answer_no_longer_allowed_counts_as_missing():
    limits, _ = make_limits()
    limits.save_answer("gpt-6-luna", "text", make_answer())

    assert limits.cached_answer("gpt-6-luna", "text", {"Mortgage": ["Payoff"]}) is None


def test_calls_are_counted_per_day_and_expire():
    limits, fake = make_limits("2026-11-17")

    assert limits.calls_today() == 0
    limits.count_call()
    limits.count_call()

    assert limits.calls_today() == 2
    assert fake.expiry["llm_calls:2026-11-17"] == COUNTER_SECONDS


def test_a_new_day_starts_from_zero():
    fake = FakeRedis()
    LLMLimits(fake, today=lambda: "2026-11-17").count_call()

    assert LLMLimits(fake, today=lambda: "2026-11-18").calls_today() == 0
