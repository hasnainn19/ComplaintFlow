"""Unit tests for workers/llm_worker.py, with fakes in place of Kafka, Postgres, Redis and the LLM."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import openai
import pytest

from pipeline.classifiers.llm import LLMAnswer
from pipeline.config import Settings
from pipeline.openai_api import OpenAIUnavailable
from pipeline.schemas import (
    BaselineGuess,
    ClassifiedEvent,
    FailedMessage,
    LLMClassification,
    NeedsLLMMessage,
    ProductIssuePair,
    ReviewMessage,
)
from workers import llm_worker as worker

ALLOWED_ISSUES = {"Credit card": ["Fees or interest"], "Mortgage": ["Payoff"]}

SETTINGS = Settings(_env_file=None, llm_daily_cap=500, llm_confidence_threshold=0.60)


TOP_PAIRS = [
    ProductIssuePair(product="Credit card", issue="Fees or interest"),
    ProductIssuePair(product="Mortgage", issue="Payoff"),
]


def make_needs(baseline_product: str = "Credit card", baseline_confidence: float = 0.70) -> NeedsLLMMessage:
    return NeedsLLMMessage(
        complaint_id="8123456",
        narrative="I was charged a late fee even though I paid on time.",
        source="replay",
        enqueued_at=datetime.now(timezone.utc),
        baseline=BaselineGuess(
            product=baseline_product,
            product_confidence=baseline_confidence,
            issue="Fees or interest" if baseline_product == "Credit card" else "Payoff",
            issue_confidence=0.40,
            model_version="baseline-v1",
            top_pairs=TOP_PAIRS,
        ),
    )


def make_classification(confidence: float = 0.85) -> LLMClassification:
    return LLMClassification.model_validate(
        {
            "product": "Credit card",
            "issue": "Fees or interest",
            "urgency": "medium",
            "urgency_reason": "A fee was charged, but no money is at immediate risk.",
            "summary": "The customer was charged a late fee despite paying on time.",
            "confidence": confidence,
        },
        context={"allowed_issues": ALLOWED_ISSUES},
    )


def make_answer(classification: LLMClassification | None) -> LLMAnswer:
    return LLMAnswer(
        classification=classification, model="gpt-6-luna", input_tokens=1000, output_tokens=100, cost_usd=0.00015
    )


class FakeMessage:
    def __init__(self, value: bytes):
        self._value = value

    def value(self):
        return self._value

    def key(self):
        return b"8123456"

    def topic(self):
        return "complaints.needs_llm"

    def partition(self):
        return 0

    def offset(self):
        return 7


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, value))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0

    def topics(self) -> list[str]:
        return [topic for topic, _ in self.sent]

    def last(self, topic: str) -> bytes:
        return [value for sent_topic, value in self.sent if sent_topic == topic][-1]


class FakeClassifier:
    """Returns the given answer, or raises the given error, and counts how often it was asked."""

    def __init__(self, answer: LLMAnswer | None = None, error: Exception | None = None):
        self.client = SimpleNamespace(model="gpt-6-luna")
        self.allowed_issues = ALLOWED_ISSUES
        self._answer = answer
        self.error = error
        self.calls = 0
        self.baseline_pairs = None

    def answer(self, narrative, baseline_pairs=()):
        self.calls += 1
        self.baseline_pairs = list(baseline_pairs)
        if self.error:
            raise self.error

        return self._answer


class FakeCache:
    def __init__(self, cached: LLMClassification | None = None):
        self.cached = cached
        self.saved = []

    def get(self, model, narrative, allowed_issues):
        return self.cached

    def save(self, model, narrative, answer):
        self.saved.append(answer)


class FakeCounter:
    def __init__(self, calls: int = 0):
        self.calls = calls

    def count(self):
        return self.calls

    def add_call(self):
        self.calls += 1


class FakeDatabase:
    def __init__(self, monkeypatch):
        self.results = {}

        monkeypatch.setattr(worker, "insert_result", self.insert_result)
        monkeypatch.setattr(worker, "get_result", self.get_result)

    def insert_result(self, conn, result):
        self.results.setdefault(result.complaint_id, result)

    def get_result(self, conn, complaint_id):
        return self.results.get(complaint_id)


@pytest.fixture
def db(monkeypatch):
    return FakeDatabase(monkeypatch)


def run_handle(classifier, producer, cache=None, counter=None, needs=None, value=None) -> str:
    message = FakeMessage(value if value is not None else (needs or make_needs()).model_dump_json().encode())

    return worker.handle(
        message, classifier, cache or FakeCache(), counter or FakeCounter(), None, producer, SETTINGS
    )


def test_confident_answer_is_saved_cached_counted_and_announced(db):
    producer, cache, counter = FakeProducer(), FakeCache(), FakeCounter()

    outcome = run_handle(FakeClassifier(make_answer(make_classification())), producer, cache, counter)

    assert outcome == "llm"
    result = db.results["8123456"]
    assert (result.decided_by, result.status, result.summary[:12]) == ("llm", "done", "The customer")
    assert result.cost_usd == 0.00015
    assert result.latency_ms >= 0
    assert cache.saved == [make_classification()]
    assert counter.calls == 1
    assert producer.topics() == ["complaints.classified"]
    assert ClassifiedEvent.model_validate_json(producer.last("complaints.classified")).result == result


def test_the_baselines_top_pairs_are_passed_to_the_classifier(db):
    classifier = FakeClassifier(make_answer(make_classification()))

    run_handle(classifier, FakeProducer())

    assert classifier.baseline_pairs == TOP_PAIRS


def test_unsure_answer_is_saved_and_sent_to_review(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(make_answer(make_classification(confidence=0.40))), producer)

    assert outcome == "review"
    assert db.results["8123456"].review_reason == "low_llm_confidence"
    assert producer.topics() == ["complaints.review", "complaints.classified"]
    review = ReviewMessage.model_validate_json(producer.last("complaints.review"))
    assert (review.review_reason, review.llm.confidence) == ("low_llm_confidence", 0.40)


def test_disagreement_with_a_fairly_sure_baseline_goes_to_review(db):
    producer = FakeProducer()
    needs = make_needs(baseline_product="Mortgage", baseline_confidence=0.75)

    outcome = run_handle(FakeClassifier(make_answer(make_classification())), producer, needs=needs)

    assert outcome == "review"
    assert db.results["8123456"].review_reason == "disagreement"


def test_answer_invalid_twice_falls_back_to_review_with_its_cost(db):
    producer, cache = FakeProducer(), FakeCache()

    outcome = run_handle(FakeClassifier(make_answer(None)), producer, cache)

    assert outcome == "baseline_fallback"
    result = db.results["8123456"]
    assert (result.decided_by, result.review_reason, result.cost_usd) == ("baseline_fallback", "invalid_output", 0.00015)
    assert cache.saved == []
    assert ReviewMessage.model_validate_json(producer.last("complaints.review")).llm is None


def test_cached_answer_costs_nothing_and_skips_the_llm(db):
    classifier, counter = FakeClassifier(), FakeCounter()

    outcome = run_handle(classifier, FakeProducer(), FakeCache(cached=make_classification()), counter)

    assert outcome == "llm"
    assert db.results["8123456"].cost_usd == 0.0
    assert classifier.calls == 0
    assert counter.calls == 0


def test_daily_cap_reached_falls_back_without_calling_the_llm(db):
    classifier = FakeClassifier(make_answer(make_classification()))

    outcome = run_handle(classifier, FakeProducer(), counter=FakeCounter(calls=500))

    assert outcome == "baseline_fallback"
    assert db.results["8123456"].review_reason == "llm_unavailable"
    assert classifier.calls == 0


def test_unavailable_llm_falls_back_to_the_baseline_answer(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(error=OpenAIUnavailable("No LLM API key is set")), producer)

    assert outcome == "baseline_fallback"
    result = db.results["8123456"]
    assert (result.product, result.decided_by, result.review_reason) == ("Credit card", "baseline_fallback", "llm_unavailable")
    assert producer.topics() == ["complaints.review", "complaints.classified"]


def test_temporary_llm_error_is_raised_for_a_retry(db):
    error = openai.APITimeoutError(request=None)

    with pytest.raises(openai.APITimeoutError):
        run_handle(FakeClassifier(error=error), FakeProducer())

    assert db.results == {}


def test_repeated_message_is_announced_again_without_calling_the_llm(db):
    classifier = FakeClassifier(make_answer(make_classification()))
    run_handle(classifier, FakeProducer())
    producer = FakeProducer()

    outcome = run_handle(classifier, producer)

    assert outcome == "repeat"
    assert classifier.calls == 1
    assert producer.topics() == ["complaints.classified"]


def test_invalid_message_goes_to_the_dead_letter_topic(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(), producer, value=b"not json")

    assert outcome == "dlq"
    failed = FailedMessage.model_validate_json(producer.last("complaints.dlq"))
    assert failed.retry.target_topic == "complaints.needs_llm"
