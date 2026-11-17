"""Integration tests for pipeline/db.py against a real PostgreSQL started in Docker."""

from __future__ import annotations

from datetime import date, datetime, timezone

import psycopg
import pytest

from pipeline import db
from pipeline.embeddings import EMBEDDING_DIM
from pipeline.schemas import ComplaintMessage, ResultRecord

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
