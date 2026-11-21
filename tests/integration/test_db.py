"""Integration tests for pipeline/db.py against a real PostgreSQL started in Docker."""

from __future__ import annotations

from datetime import date, datetime, timezone

import psycopg
import pytest

from pipeline import db
from pipeline.embeddings import EMBEDDING_DIM
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, ResultRecord

pytestmark = pytest.mark.integration


def make_complaint(complaint_id: str = "8123456") -> ComplaintMessage:
    return ComplaintMessage(
        complaint_id=complaint_id,
        narrative="I was charged a late fee even though I paid on time.",
        date_received=date(2026, 3, 2),
        company="EXAMPLE BANK",
        state="DE",
        tags=["Servicemember"],
        source="replay",
        enqueued_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
    )


def make_result(complaint_id: str = "8123456") -> ResultRecord:
    return ResultRecord(
        complaint_id=complaint_id,
        product="Credit card",
        issue="Fees or interest",
        urgency="medium",
        decided_by="baseline",
        status="done",
        baseline_product="Credit card",
        baseline_product_conf=0.91,
        baseline_issue="Fees or interest",
        baseline_issue_conf=0.42,
        baseline_version="baseline-v1",
    )


def test_complaint_is_saved_once(conn):
    assert db.insert_complaint(conn, make_complaint(), true_product="Credit card") is True
    assert db.insert_complaint(conn, make_complaint()) is False

    saved = db.get_complaint(conn, "8123456")
    assert saved["tags"] == ["Servicemember"]
    assert saved["true_product"] == "Credit card"
    assert saved["date_received"] == date(2026, 3, 2)


def test_result_is_saved_once_and_reads_back(conn):
    db.insert_complaint(conn, make_complaint())

    assert db.insert_result(conn, make_result()) is True
    assert db.insert_result(conn, make_result()) is False

    saved = db.get_result(conn, "8123456")
    assert saved.product == "Credit card"
    assert saved.baseline_product_conf == pytest.approx(0.91)
    assert saved.cost_usd == 0.0
    assert saved.created_at is not None


def test_a_classifier_result_for_review_reads_back(conn):
    db.insert_complaint(conn, make_complaint())
    result = ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        decided_by="model",
        status="needs_review",
        review_reason="low_confidence",
        confidence=0.21,
        model_version="classifier-v1",
    )

    db.insert_result(conn, result)

    saved = db.get_result(conn, "8123456")
    assert (saved.decided_by, saved.review_reason, saved.model_version) == ("model", "low_confidence", "classifier-v1")
    assert saved.confidence == pytest.approx(0.21)
    assert saved.urgency is None


def test_missing_rows_return_none(conn):
    assert db.get_complaint(conn, "does-not-exist") is None
    assert db.get_result(conn, "does-not-exist") is None


def test_result_needs_an_existing_complaint(conn):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        db.insert_result(conn, make_result("no-such-complaint"))


def test_database_rejects_an_invalid_status(conn):
    db.insert_complaint(conn, make_complaint())

    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO results (complaint_id, product, issue, decided_by, status) "
            "VALUES ('8123456', 'Credit card', 'Fees', 'baseline', 'finished')"
        )


def test_transaction_rolls_back_both_inserts_on_error(conn):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with conn.transaction():
            db.insert_complaint(conn, make_complaint("a"))
            db.insert_result(conn, make_result("b"))  # no complaint "b", so this fails

    assert db.get_complaint(conn, "a") is None


def make_enrichment(complaint_id: str = "8123456", input_tokens: int = 300) -> EnrichmentRecord:
    return EnrichmentRecord(
        complaint_id=complaint_id,
        narrative_hash=db.narrative_hash("I was charged a late fee even though I paid on time."),
        urgency="medium",
        urgency_reason="A fee was charged, but no money is at immediate risk.",
        summary="The customer was charged a late fee despite paying on time.",
        llm_model="gpt-6-luna",
        input_tokens=input_tokens,
        output_tokens=60 if input_tokens else 0,
        cost_usd=0.00006 if input_tokens else 0.0,
    )


def test_narrative_hash_ignores_case_and_surrounding_spaces():
    assert db.narrative_hash("  Late Fee charged ") == db.narrative_hash("late fee charged")
    assert db.narrative_hash("late fee charged") != db.narrative_hash("late fee refunded")


def test_enrichment_is_saved_once_and_reads_back(conn):
    db.insert_complaint(conn, make_complaint())

    assert db.insert_enrichment(conn, make_enrichment()) is True
    assert db.insert_enrichment(conn, make_enrichment()) is False

    saved = db.get_enrichment(conn, "8123456")
    assert (saved.urgency, saved.input_tokens) == ("medium", 300)
    assert saved.created_at is not None


def test_an_llm_made_enrichment_is_found_by_its_text(conn):
    db.insert_complaint(conn, make_complaint("a"))
    db.insert_complaint(conn, make_complaint("b"))
    db.insert_enrichment(conn, make_enrichment("a"))
    db.insert_enrichment(conn, make_enrichment("b", input_tokens=0))  # a reused copy

    found = db.find_enrichment_for_text(conn, make_enrichment().narrative_hash)

    assert found.complaint_id == "a"
    assert db.find_enrichment_for_text(conn, db.narrative_hash("other text")) is None


def test_only_llm_calls_count_towards_today(conn):
    for complaint_id, tokens in [("a", 300), ("b", 300), ("c", 0)]:
        db.insert_complaint(conn, make_complaint(complaint_id))
        db.insert_enrichment(conn, make_enrichment(complaint_id, input_tokens=tokens))

    assert db.llm_calls_today(conn) == 2


def direction(*weights: float) -> list[float]:
    """A vector pointing mostly along the first few dimensions, padded with zeros."""

    return list(weights) + [0.0] * (EMBEDDING_DIM - len(weights))


def save_example(conn, complaint_id: str, issue: str, embedding: list[float]) -> None:
    db.insert_training_examples(
        conn,
        [
            {
                "complaint_id": complaint_id,
                "product": "Credit card",
                "issue": issue,
                "narrative": f"complaint about {issue}",
                "embedding": embedding,
            }
        ],
    )


def test_nearest_examples_come_first(conn):
    save_example(conn, "far", "Far away", direction(0.0, 0.0, 1.0))
    save_example(conn, "near", "Nearest", direction(1.0, 0.1, 0.0))
    save_example(conn, "middle", "In between", direction(1.0, 1.0, 0.0))

    examples = db.similar_examples(conn, direction(1.0, 0.0, 0.0), k=3)

    assert [example.issue for example in examples] == ["Nearest", "In between", "Far away"]
    assert examples[0].narrative == "complaint about Nearest"
    assert examples[0].product == "Credit card"


def test_only_k_similar_examples_are_returned(conn):
    for i in range(10):
        save_example(conn, f"c-{i}", f"Issue {i}", direction(1.0, float(i)))

    assert len(db.similar_examples(conn, direction(1.0, 0.0), k=5)) == 5


def test_no_training_examples_gives_an_empty_list(conn):
    assert db.similar_examples(conn, direction(1.0), k=5) == []
