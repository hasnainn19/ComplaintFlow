"""End-to-end tests of the baseline worker against real Kafka and PostgreSQL started in Docker."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
from confluent_kafka import Consumer, Message
from psycopg import sql

from pipeline import db
from pipeline.classifiers.baseline import BaselineClassifier
from pipeline.config import Settings
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_DLQ,
    TOPIC_NEEDS_LLM,
    TOPIC_RAW,
    TOPIC_RETRY,
    commit,
    decode,
    make_consumer,
    make_producer,
    send,
)
from pipeline.schemas import (
    ClassifiedEvent,
    ComplaintMessage,
    FailedMessage,
    NeedsLLMMessage,
)
from scripts import train_baseline as tb
from workers import baseline_worker, retry_worker

pytestmark = pytest.mark.integration

# Routing thresholds that force each path: every confidence clears 0, and none can reach 1.01
ALWAYS_TRUST = 0.0
NEVER_TRUST = 1.01

FAR_FUTURE = datetime(2100, 1, 1, tzinfo=timezone.utc)

REPO_ROOT = Path(__file__).parents[2]

PAIRS = {
    ("Credit card", "Fees or interest"): "annual fee charged twice on my card statement",
    ("Mortgage", "Trouble during payment process"): "mortgage payment lost by the servicer escrow",
}


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory) -> Path:
    """A tiny model trained on the fly, so the tests don't need the real model files."""

    rows = [
        {
            "complaint_id": f"{product}-{i}",
            "date_received": date(2026, 1, 1) + timedelta(days=i),
            "narrative": f"{text} complaint number {i}",
            "product": product,
            "issue": issue,
        }
        for i in range(30)
        for (product, issue), text in PAIRS.items()
    ]
    frame = pd.DataFrame(rows)

    settings = tb.BaselineSettings(max_features=500, calibration_folds=2, n_jobs=1)
    directory = tmp_path_factory.mktemp("baseline")
    tb.save(tb.train(frame, frame, settings), directory)

    return directory


@pytest.fixture(scope="module")
def classifier(model_dir) -> BaselineClassifier:
    return BaselineClassifier.load(model_dir)


def new_complaint() -> ComplaintMessage:
    """A complaint with a fresh ID, so tests sharing the Kafka topics never see each other's messages."""

    return ComplaintMessage(
        complaint_id=f"it-{uuid4().hex}",
        narrative="I was charged the annual fee twice on my card statement.",
        source="api",
        enqueued_at=datetime.now(timezone.utc),
    )


def new_consumer(settings: Settings, topic: str) -> Consumer:
    """A consumer in its own new group, so it reads the topic from the beginning."""

    return make_consumer(f"test-{uuid4().hex}", [topic], settings)


def poll_for(consumer: Consumer, key: str, timeout: float = 30.0) -> Message | None:
    """Wait for the message with this key, skipping messages from other tests."""

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        message = consumer.poll(1.0)
        if message is not None and not message.error() and message.key() == key.encode():
            return message

    return None


def count_rows(conn, table: str, complaint_ids: list[str]) -> int:
    """How many rows in this table belong to the given complaints."""

    query = sql.SQL("SELECT count(*) AS n FROM {} WHERE complaint_id = ANY(%s)").format(
        sql.Identifier(table)
    )

    return conn.execute(query, (complaint_ids,)).fetchone()["n"]


def wait_for_results(conn, complaint_ids: list[str], at_least: int, timeout: float) -> int:
    """Poll the database until at least this many results are saved, or the timeout passes."""

    deadline = time.monotonic() + timeout

    while True:
        count = count_rows(conn, "results", complaint_ids)
        if count >= at_least or time.monotonic() > deadline:
            return count
        time.sleep(0.2)


def start_worker(settings: Settings, model_dir: Path) -> subprocess.Popen:
    """Run the real baseline worker as its own process, pointed at the test containers."""

    env = {
        **os.environ,
        "KAFKA_BOOTSTRAP_SERVERS": settings.kafka_bootstrap_servers,
        "DATABASE_URL": settings.database_url,
        "BASELINE_MODEL_DIR": str(model_dir),
        "BASELINE_CONFIDENCE_THRESHOLD": str(ALWAYS_TRUST),
    }

    return subprocess.Popen(
        [sys.executable, "-m", "workers.baseline_worker"],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_confident_complaint_is_saved_and_announced(settings, conn, classifier):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    worker = new_consumer(settings, TOPIC_RAW)
    message = poll_for(worker, complaint.complaint_id)
    assert message is not None, "complaint never arrived on complaints.raw"

    baseline_worker.handle(message, classifier, conn, producer, threshold=ALWAYS_TRUST)
    commit(worker, message)
    worker.close()

    result = db.get_result(conn, complaint.complaint_id)
    assert result.decided_by == "baseline"
    assert (result.product, result.issue) == ("Credit card", "Fees or interest")

    listener = new_consumer(settings, TOPIC_CLASSIFIED)
    event_message = poll_for(listener, complaint.complaint_id)
    listener.close()

    assert event_message is not None, "no event on complaints.classified"
    assert decode(event_message, ClassifiedEvent).result == result


def test_unsure_complaint_goes_to_the_llm_topic(settings, conn, classifier):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    worker = new_consumer(settings, TOPIC_RAW)
    message = poll_for(worker, complaint.complaint_id)
    assert message is not None, "complaint never arrived on complaints.raw"

    baseline_worker.handle(message, classifier, conn, producer, threshold=NEVER_TRUST)
    commit(worker, message)
    worker.close()

    assert db.get_complaint(conn, complaint.complaint_id) is not None
    assert db.get_result(conn, complaint.complaint_id) is None

    listener = new_consumer(settings, TOPIC_NEEDS_LLM)
    forwarded = poll_for(listener, complaint.complaint_id)
    listener.close()

    assert forwarded is not None, "nothing on complaints.needs_llm"
    sent_on = decode(forwarded, NeedsLLMMessage)
    assert sent_on.narrative == complaint.narrative
    assert sent_on.baseline.product == "Credit card"


def test_crash_before_commit_redelivers_the_message_and_saves_once(settings, conn, classifier):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    # All three consumers share one group, like copies of the same worker
    group = f"test-{uuid4().hex}"

    # The first worker does all the work but stops before committing the offset.
    # Closing without a commit stands in for a crash; after a real crash Kafka
    # would wait for the session timeout before handing the partition on
    first = make_consumer(group, [TOPIC_RAW], settings)
    message = poll_for(first, complaint.complaint_id)
    assert message is not None, "complaint never arrived on complaints.raw"

    baseline_worker.handle(message, classifier, conn, producer, threshold=ALWAYS_TRUST)
    first.close()

    # The replacement worker is given the same message again, and processes it again
    second = make_consumer(group, [TOPIC_RAW], settings)
    redelivered = poll_for(second, complaint.complaint_id)
    assert redelivered is not None, "message was not redelivered after the crash"
    assert redelivered.offset() == message.offset()

    baseline_worker.handle(redelivered, classifier, conn, producer, threshold=ALWAYS_TRUST)
    commit(second, redelivered)
    second.close()

    # Processed twice, saved once
    assert count_rows(conn, "results", [complaint.complaint_id]) == 1

    # Now that the offset is committed, the group does not see the message again
    third = make_consumer(group, [TOPIC_RAW], settings)
    assert poll_for(third, complaint.complaint_id, timeout=10) is None
    third.close()


def test_message_that_always_fails_is_dead_lettered_after_the_last_retry(settings, classifier):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    # A closed connection makes every attempt fail, like a database that never comes back
    broken_conn = db.connect(settings)
    broken_conn.close()

    baseline = new_consumer(settings, TOPIC_RAW)
    retries = new_consumer(settings, TOPIC_RETRY)
    last_attempt = settings.max_retry_attempts + 1

    # Play both workers' parts in turn: each failure is scheduled for a retry,
    # until the failure after the last retry, which goes to the dead-letter topic
    for attempt in range(1, last_attempt + 1):
        message = poll_for(baseline, complaint.complaint_id)
        assert message is not None, f"attempt {attempt} never arrived on complaints.raw"

        # What the baseline worker's loop does when handle() raises
        with pytest.raises(Exception) as failure:
            baseline_worker.handle(
                message, classifier, broken_conn, producer, threshold=ALWAYS_TRUST
            )
        assert baseline_worker.schedule_retry(baseline, producer, message, failure.value, settings)
        commit(baseline, message)

        if attempt == last_attempt:
            break

        retry_message = poll_for(retries, complaint.complaint_id)
        assert retry_message is not None, f"attempt {attempt} was not scheduled for a retry"

        # Counts up each round only if the attempt header survived the trip through Kafka
        assert decode(retry_message, FailedMessage).retry.attempt == attempt

        # Pretend the wait is over, skipping the real 5s, 30s and 120s backoff
        assert retry_worker.handle(retry_message, producer, now=FAR_FUTURE) == 0
        commit(retries, retry_message)

    baseline.close()
    retries.close()

    dead_letters = new_consumer(settings, TOPIC_DLQ)
    dead = poll_for(dead_letters, complaint.complaint_id)
    dead_letters.close()

    assert dead is not None, "message never reached complaints.dlq"
    failed = decode(dead, FailedMessage)
    assert failed.retry.attempt == last_attempt
    assert failed.retry.target_topic == TOPIC_RAW
    assert "OperationalError" in failed.retry.last_error
    assert ComplaintMessage.model_validate(failed.message) == complaint


def test_worker_killed_mid_replay_loses_nothing_and_saves_nothing_twice(
    settings, conn, model_dir
):
    producer = make_producer(settings)
    complaints = [new_complaint() for _ in range(200)]
    for complaint in complaints:
        send(producer, TOPIC_RAW, complaint.complaint_id, complaint)
    ids = [complaint.complaint_id for complaint in complaints]

    # Kill the worker outright once it is part way through: no chance to finish or commit
    first = start_worker(settings, model_dir)
    done_at_kill = wait_for_results(conn, ids, at_least=20, timeout=60)
    first.kill()
    first.wait()

    assert 0 < done_at_kill < len(ids), "the worker was not stopped part way through"

    # Kafka hands the dead worker's partitions to the new one only after its session
    # times out (45 seconds by default), so allow for that wait
    second = start_worker(settings, model_dir)
    try:
        done = wait_for_results(conn, ids, at_least=len(ids), timeout=120)
    finally:
        second.terminate()
        second.wait()

    assert done == len(ids), f"{len(ids) - done} complaints were lost"

    assert count_rows(conn, "complaints", ids) == len(ids)
