"""Unit tests for workers/enrichment_worker.py, with fakes in place of Kafka, Postgres and the LLM."""

from __future__ import annotations

from datetime import datetime, timezone

import openai
import pytest

from pipeline.config import Settings
from pipeline.enricher import EnrichmentAnswer
from pipeline.openai_api import OpenAIUnavailable
from pipeline.schemas import ComplaintMessage, EnrichedEvent, Enrichment, FailedMessage
from workers import enrichment_worker as worker

SETTINGS = Settings(_env_file=None, llm_daily_cap=500)

NARRATIVE = "I was charged a late fee even though I paid on time."

ENRICHMENT = Enrichment(
    urgency="medium",
    urgency_reason="A fee was charged, but no money is at immediate risk.",
    summary="The customer was charged a late fee despite paying on time.",
)


def make_complaint(complaint_id: str = "8123456", narrative: str = NARRATIVE) -> ComplaintMessage:
    return ComplaintMessage(
        complaint_id=complaint_id,
        narrative=narrative,
        source="replay",
        enqueued_at=datetime.now(timezone.utc),
    )


def make_answer(enrichment: Enrichment | None = ENRICHMENT) -> EnrichmentAnswer:
    return EnrichmentAnswer(
        enrichment=enrichment, model="gpt-6-luna", input_tokens=400, output_tokens=60, cost_usd=0.00007
    )


class FakeMessage:
    def __init__(self, value: bytes):
        self._value = value

    def value(self):
        return self._value

    def key(self):
        return b"8123456"

    def topic(self):
        return "complaints.raw"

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


class FakeEnricher:
    """Returns the given answer, or raises the given error, and counts how often it was asked."""

    model = "gpt-6-luna"

    def __init__(self, answer: EnrichmentAnswer | None = None, error: Exception | None = None):
        self.answer = answer or make_answer()
        self.error = error
        self.calls = 0

    def enrich(self, narrative):
        self.calls += 1
        if self.error:
            raise self.error

        return self.answer


class FakeDatabase:
    """Keeps complaints and enrichments in dicts, with the same lookups as pipeline/db.py."""

    def __init__(self, monkeypatch):
        self.complaints = {}
        self.enrichments = {}

        monkeypatch.setattr(worker, "insert_complaint", self.insert_complaint)
        monkeypatch.setattr(worker, "insert_enrichment", self.insert_enrichment)
        monkeypatch.setattr(worker, "get_enrichment", self.get_enrichment)
        monkeypatch.setattr(worker, "find_enrichment_for_text", self.find_enrichment_for_text)
        monkeypatch.setattr(worker, "llm_calls_today", self.llm_calls_today)

    def insert_complaint(self, conn, complaint):
        self.complaints.setdefault(complaint.complaint_id, complaint)

    def insert_enrichment(self, conn, record):
        self.enrichments.setdefault(record.complaint_id, record)

    def get_enrichment(self, conn, complaint_id):
        return self.enrichments.get(complaint_id)

    def find_enrichment_for_text(self, conn, text_hash):
        matches = [
            record
            for record in self.enrichments.values()
            if record.narrative_hash == text_hash and record.input_tokens > 0
        ]
        return matches[-1] if matches else None

    def llm_calls_today(self, conn):
        return sum(1 for record in self.enrichments.values() if record.input_tokens > 0)


@pytest.fixture
def db(monkeypatch):
    return FakeDatabase(monkeypatch)


def run_handle(enricher, producer=None, complaint=None, value=None, settings=SETTINGS) -> str:
    message = FakeMessage(value if value is not None else (complaint or make_complaint()).model_dump_json().encode())

    return worker.handle(message, enricher, None, producer or FakeProducer(), settings)


def test_llm_answer_is_saved_with_its_cost_and_the_complaint(db):
    outcome = run_handle(FakeEnricher())

    assert outcome == "llm"
    record = db.enrichments["8123456"]
    assert (record.urgency, record.summary) == ("medium", ENRICHMENT.summary)
    assert (record.llm_model, record.input_tokens, record.cost_usd) == ("gpt-6-luna", 400, 0.00007)
    assert record.latency_ms >= 0
    assert "8123456" in db.complaints


def test_the_same_text_reuses_the_earlier_answer_for_free(db):
    enricher = FakeEnricher()
    run_handle(enricher)

    outcome = run_handle(enricher, complaint=make_complaint("8123457", f"  {NARRATIVE.upper()} "))

    assert outcome == "reused"
    assert enricher.calls == 1
    reused = db.enrichments["8123457"]
    assert (reused.summary, reused.input_tokens, reused.cost_usd) == (ENRICHMENT.summary, 0, 0.0)


def test_repeated_message_is_skipped(db):
    enricher = FakeEnricher()
    run_handle(enricher)

    assert run_handle(enricher) == "repeat"
    assert enricher.calls == 1


def test_daily_cap_reached_skips_the_llm(db):
    enricher = FakeEnricher()
    settings = Settings(_env_file=None, llm_daily_cap=1)
    run_handle(enricher, settings=settings)

    outcome = run_handle(enricher, complaint=make_complaint("8123457", "Another complaint."), settings=settings)

    assert outcome == "capped"
    assert enricher.calls == 1
    assert "8123457" not in db.enrichments


def test_unavailable_llm_leaves_the_complaint_without_a_summary(db):
    outcome = run_handle(FakeEnricher(error=OpenAIUnavailable("No LLM API key is set")))

    assert outcome == "unavailable"
    assert db.enrichments == {}
    assert "8123456" in db.complaints


def test_no_valid_answer_leaves_the_complaint_without_a_summary(db):
    outcome = run_handle(FakeEnricher(make_answer(enrichment=None)))

    assert outcome == "invalid_output"
    assert db.enrichments == {}


def test_temporary_llm_error_is_raised_for_a_retry(db):
    with pytest.raises(openai.APITimeoutError):
        run_handle(FakeEnricher(error=openai.APITimeoutError(request=None)))

    assert db.enrichments == {}


def test_invalid_message_goes_to_the_dead_letter_topic(db):
    producer = FakeProducer()

    outcome = run_handle(FakeEnricher(), producer, value=b"not json")

    assert outcome == "dlq"
    topic, value = producer.sent[-1]
    assert topic == "complaints.dlq"
    assert FailedMessage.model_validate_json(value).retry.target_topic == "complaints.raw"


def announced(producer: FakeProducer) -> list[EnrichedEvent]:
    return [
        EnrichedEvent.model_validate_json(value) for topic, value in producer.sent if topic == "complaints.enriched"
    ]


def test_a_saved_answer_is_announced(db):
    producer = FakeProducer()

    run_handle(FakeEnricher(), producer)

    [event] = announced(producer)
    assert (event.complaint_id, event.enrichment.summary) == ("8123456", ENRICHMENT.summary)


def test_a_reused_answer_is_announced(db):
    enricher = FakeEnricher()
    run_handle(enricher)
    producer = FakeProducer()

    run_handle(enricher, producer, complaint=make_complaint("8123457"))

    assert [event.complaint_id for event in announced(producer)] == ["8123457"]


def test_a_repeated_message_announces_the_saved_answer_again(db):
    enricher = FakeEnricher()
    run_handle(enricher)
    producer = FakeProducer()

    run_handle(enricher, producer)

    [event] = announced(producer)
    assert event.enrichment == db.enrichments["8123456"]


@pytest.mark.parametrize(
    "enricher",
    [FakeEnricher(error=OpenAIUnavailable("No LLM API key is set")), FakeEnricher(make_answer(enrichment=None))],
)
def test_nothing_is_announced_without_a_summary(db, enricher):
    producer = FakeProducer()

    run_handle(enricher, producer)

    assert announced(producer) == []
