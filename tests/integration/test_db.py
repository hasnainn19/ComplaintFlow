"""Integration tests for pipeline/db.py against a real PostgreSQL started in Docker."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from pipeline import db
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
        confidence=0.91,
        model_version="classifier-v1",
        decided_by="model",
        status="done",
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
    assert (saved.product, saved.model_version) == ("Credit card", "classifier-v1")
    assert saved.confidence == pytest.approx(0.91)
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
            "INSERT INTO results (complaint_id, product, issue, confidence, model_version, decided_by, status) "
            "VALUES ('8123456', 'Credit card', 'Fees', 0.9, 'classifier-v1', 'model', 'finished')"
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


def test_only_llm_made_summaries_count_as_summarised_texts(conn):
    db.insert_complaint(conn, make_complaint("a"))
    db.insert_complaint(conn, make_complaint("b"))
    db.insert_enrichment(conn, make_enrichment("b", input_tokens=0))  # a reused copy alone cannot be reused
    text = make_enrichment().narrative_hash
    other = db.narrative_hash("other text")

    assert db.summarised_texts(conn, [text, other]) == set()

    db.insert_enrichment(conn, make_enrichment("a"))

    assert db.summarised_texts(conn, [text, other]) == {text}


def test_only_llm_calls_count_towards_today(conn):
    for complaint_id, tokens in [("a", 300), ("b", 300), ("c", 0)]:
        db.insert_complaint(conn, make_complaint(complaint_id))
        db.insert_enrichment(conn, make_enrichment(complaint_id, input_tokens=tokens))

    assert db.llm_calls_today(conn) == 2


def received(conn, complaint_id: str, at: datetime) -> None:
    """Set when a complaint arrived, so the order of saved rows does not depend on timing."""

    conn.execute("UPDATE complaints SET received_at = %s WHERE complaint_id = %s", (at, complaint_id))


def classified(conn, complaint_id: str, at: datetime) -> None:
    """Set when a complaint arrived and its result was saved, as if it was classified at once."""

    received(conn, complaint_id, at)
    conn.execute(
        "UPDATE results SET created_at = %s, updated_at = %s WHERE complaint_id = %s", (at, at, complaint_id)
    )


def test_recent_complaints_come_newest_first_with_what_has_been_saved(conn):
    for hour, complaint_id in enumerate(["a", "b", "c"]):
        db.insert_complaint(conn, make_complaint(complaint_id))
        received(conn, complaint_id, datetime(2026, 11, 20, hour, tzinfo=timezone.utc))

    db.insert_result(conn, make_result("b"))
    classified(conn, "b", datetime(2026, 11, 20, 1, tzinfo=timezone.utc))
    db.insert_enrichment(conn, make_enrichment("c"))

    newest, middle, oldest = db.recent_complaints(conn, limit=10)

    assert [view.complaint["complaint_id"] for view in (newest, middle, oldest)] == ["c", "b", "a"]
    assert (newest.result, newest.enrichment.summary[:12]) == (None, "The customer")
    assert (middle.result.product, middle.enrichment) == ("Credit card", None)
    assert (oldest.result, oldest.enrichment) == (None, None)
    assert len(db.recent_complaints(conn, limit=2)) == 2


def test_a_complaint_reviewed_just_now_counts_as_recent(conn):
    for hour, complaint_id in enumerate(["old", "new"]):
        db.insert_complaint(conn, make_complaint(complaint_id))
        db.insert_result(conn, make_result(complaint_id))
        classified(conn, complaint_id, datetime(2026, 11, 20, hour, tzinfo=timezone.utc))

    # A reviewer decided the older complaint a day later
    reviewed_at = datetime(2026, 11, 21, tzinfo=timezone.utc)
    conn.execute("UPDATE results SET updated_at = %s WHERE complaint_id = 'old'", (reviewed_at,))

    assert [view.complaint["complaint_id"] for view in db.recent_complaints(conn, limit=10)] == ["old", "new"]


def test_recent_complaints_skip_an_offset_and_count_them_all(conn):
    for hour, complaint_id in enumerate(["a", "b", "c"]):
        db.insert_complaint(conn, make_complaint(complaint_id))
        received(conn, complaint_id, datetime(2026, 11, 20, hour, tzinfo=timezone.utc))

    page = db.recent_complaints(conn, limit=1, offset=1)

    assert [view.complaint["complaint_id"] for view in page] == ["b"]
    assert db.recent_complaints_count(conn) == 3


def test_an_excluded_complaint_is_left_out_of_the_page_and_the_count(conn):
    for hour, complaint_id in enumerate(["a", "b", "c"]):
        db.insert_complaint(conn, make_complaint(complaint_id))
        received(conn, complaint_id, datetime(2026, 11, 20, hour, tzinfo=timezone.utc))

    page = db.recent_complaints(conn, limit=10, exclude="c")

    assert [view.complaint["complaint_id"] for view in page] == ["b", "a"]
    assert db.recent_complaints_count(conn, exclude="c") == 2


def test_recent_complaints_filter_by_review_and_urgency(conn):
    for complaint_id in ["waiting", "high", "plain"]:
        db.insert_complaint(conn, make_complaint(complaint_id))

    unsure = {"status": "needs_review", "review_reason": "low_confidence"}
    db.insert_result(conn, make_result("waiting").model_copy(update=unsure))
    db.insert_result(conn, make_result("plain"))
    db.insert_enrichment(conn, make_enrichment("high").model_copy(update={"urgency": "high"}))
    db.insert_enrichment(conn, make_enrichment("plain"))

    def shown(show):
        return [view.complaint["complaint_id"] for view in db.recent_complaints(conn, limit=10, show=show)]

    assert shown("waiting") == ["waiting"]
    assert shown("high") == ["high"]
    assert (db.recent_complaints_count(conn, "waiting"), db.recent_complaints_count(conn, "all")) == (1, 3)


def test_review_queue_has_undecided_complaints_oldest_first(conn):
    unsure = {"status": "needs_review", "review_reason": "low_confidence", "confidence": 0.2}
    for hour, (complaint_id, changes) in enumerate([("a", unsure), ("b", unsure), ("c", {})]):
        db.insert_complaint(conn, make_complaint(complaint_id))
        db.insert_result(conn, make_result(complaint_id).model_copy(update=changes))
        classified_at = datetime(2026, 11, 20, 5 - hour, tzinfo=timezone.utc)
        conn.execute("UPDATE results SET created_at = %s WHERE complaint_id = %s", (classified_at, complaint_id))

    db.insert_enrichment(conn, make_enrichment("a"))

    oldest, newer = db.review_queue(conn, limit=10)

    assert [view.complaint["complaint_id"] for view in (oldest, newer)] == ["b", "a"]
    assert (oldest.result.status, oldest.enrichment) == ("needs_review", None)
    assert newer.enrichment.summary[:12] == "The customer"
    assert len(db.review_queue(conn, limit=1)) == 1
    assert [view.complaint["complaint_id"] for view in db.review_queue(conn, limit=10, offset=1)] == ["a"]
    assert db.review_queue_size(conn) == 2


def waiting_for_review(conn, complaint_id: str = "8123456") -> None:
    db.insert_complaint(conn, make_complaint(complaint_id))
    unsure = {"status": "needs_review", "review_reason": "low_confidence", "confidence": 0.2}
    db.insert_result(conn, make_result(complaint_id).model_copy(update=unsure))


def saved_reviews(conn) -> list[tuple]:
    rows = conn.execute("SELECT complaint_id, reviewer, action, product, issue FROM reviews ORDER BY id").fetchall()

    return [tuple(row.values()) for row in rows]


def test_confirming_a_review_marks_the_result_decided_by_a_person(conn):
    waiting_for_review(conn)

    result, action = db.record_review(conn, "8123456", "Credit card", "Fees or interest", reviewer="demo")

    assert action == "confirmed"
    assert (result.decided_by, result.status, result.confidence) == ("human", "done", pytest.approx(0.2))
    assert db.get_result(conn, "8123456") == result
    assert saved_reviews(conn) == [("8123456", "demo", "confirmed", "Credit card", "Fees or interest")]


def test_correcting_a_review_replaces_the_answer(conn):
    waiting_for_review(conn)

    result, action = db.record_review(conn, "8123456", "Mortgage", "Payoff", reviewer="demo")

    assert (action, result.product, result.issue) == ("corrected", "Mortgage", "Payoff")
    assert saved_reviews(conn) == [("8123456", "demo", "corrected", "Mortgage", "Payoff")]


def test_only_complaints_waiting_for_review_can_be_decided(conn):
    waiting_for_review(conn)
    db.record_review(conn, "8123456", "Credit card", "Fees or interest", reviewer="demo")

    assert db.record_review(conn, "8123456", "Mortgage", "Payoff", reviewer="demo") is None
    assert db.record_review(conn, "unknown", "Mortgage", "Payoff", reviewer="demo") is None
    assert db.get_result(conn, "8123456").product == "Credit card"
    assert len(saved_reviews(conn)) == 1


def test_old_feed_complaints_are_deleted_with_everything_saved_for_them(conn):
    for complaint_id, source, days_ago in [("old-feed", "feed", 8), ("new-feed", "feed", 1), ("old-api", "api", 30)]:
        db.insert_complaint(conn, make_complaint(complaint_id).model_copy(update={"source": source}))
        received(conn, complaint_id, datetime.now(timezone.utc) - timedelta(days=days_ago))
        db.insert_result(conn, make_result(complaint_id))
        db.insert_enrichment(conn, make_enrichment(complaint_id))

    assert db.delete_old_feed(conn, older_than_days=7) == 1

    assert db.get_complaint(conn, "old-feed") is None
    assert (db.get_result(conn, "old-feed"), db.get_enrichment(conn, "old-feed")) == (None, None)
    assert db.get_complaint(conn, "new-feed") is not None
    assert db.get_complaint(conn, "old-api") is not None


def test_old_feed_complaints_a_person_reviewed_are_kept(conn):
    db.insert_complaint(conn, make_complaint("reviewed-feed").model_copy(update={"source": "feed"}))
    received(conn, "reviewed-feed", datetime.now(timezone.utc) - timedelta(days=8))
    unsure = {"status": "needs_review", "review_reason": "low_confidence", "confidence": 0.2}
    db.insert_result(conn, make_result("reviewed-feed").model_copy(update=unsure))
    db.record_review(conn, "reviewed-feed", "Mortgage", "Payoff", reviewer="demo")

    assert db.delete_old_feed(conn, older_than_days=7) == 0

    assert db.get_complaint(conn, "reviewed-feed") is not None
    assert db.get_result(conn, "reviewed-feed").decided_by == "human"
    assert saved_reviews(conn) == [("reviewed-feed", "demo", "corrected", "Mortgage", "Payoff")]


def test_pipeline_stats_count_each_stage_and_time(conn):
    results = [
        ("a", {"latency_ms": 100}),
        ("b", {"latency_ms": 200, "status": "needs_review", "review_reason": "low_confidence"}),
        ("c", {"latency_ms": 300, "decided_by": "human"}),
    ]
    for complaint_id, changes in results:
        db.insert_complaint(conn, make_complaint(complaint_id))
        db.insert_result(conn, make_result(complaint_id).model_copy(update=changes))

    db.insert_enrichment(conn, make_enrichment("a").model_copy(update={"latency_ms": 2000}))
    db.insert_enrichment(conn, make_enrichment("b", input_tokens=0).model_copy(update={"latency_ms": 5}))

    stats = db.pipeline_stats(conn)

    assert (stats["complaints"], stats["classified"], stats["enriched"]) == (3, 3, 2)
    assert (stats["needs_review"], stats["reviewed"]) == (1, 1)
    assert stats["llm_calls_today"] == 1
    assert stats["llm_cost_today_usd"] == pytest.approx(0.00006)
    assert stats["median_classification_ms"] == 200
    # A reused answer counts too: it is how long the complaint waited for a summary
    assert stats["median_enrichment_ms"] == pytest.approx(1002.5)


def test_pipeline_stats_time_only_the_last_24_hours(conn):
    for complaint_id, latency, hours_ago in [("old", 60_000, 25), ("new", 300, 1)]:
        db.insert_complaint(conn, make_complaint(complaint_id))
        db.insert_result(conn, make_result(complaint_id).model_copy(update={"latency_ms": latency}))
        db.insert_enrichment(conn, make_enrichment(complaint_id).model_copy(update={"latency_ms": latency}))

        at = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        conn.execute("UPDATE results SET created_at = %s WHERE complaint_id = %s", (at, complaint_id))
        conn.execute("UPDATE enrichments SET created_at = %s WHERE complaint_id = %s", (at, complaint_id))

    stats = db.pipeline_stats(conn)

    assert (stats["classified"], stats["enriched"]) == (2, 2)
    assert (stats["median_classification_ms"], stats["median_enrichment_ms"]) == (300, 300)


def test_pipeline_stats_with_nothing_saved(conn):
    stats = db.pipeline_stats(conn)

    assert (stats["complaints"], stats["classified"], stats["llm_cost_total_usd"]) == (0, 0, 0)
    assert stats["median_classification_ms"] is None
