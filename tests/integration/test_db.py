"""Integration tests for pipeline/db.py against a real PostgreSQL started in Docker."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import psycopg
import pytest
from testcontainers.community.postgres import PostgresContainer

from pipeline import db
from pipeline.config import Settings
from pipeline.schemas import ComplaintMessage, ResultRecord

pytestmark = pytest.mark.integration

MIGRATION = Path(__file__).parents[2] / "migrations" / "001_init.sql"


@pytest.fixture(scope="module")
def database_url():
    """Start a throwaway PostgreSQL with the same image as docker-compose.yml and load the schema."""

    with PostgresContainer("pgvector/pgvector:0.8.2-pg18", driver=None) as postgres:
        url = postgres.get_connection_url()

        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(MIGRATION.read_text())

        yield url


@pytest.fixture
def conn(database_url):
    with db.connect(Settings(_env_file=None, database_url=database_url)) as connection:
        yield connection

        connection.execute("TRUNCATE reviews, results, complaints")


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
