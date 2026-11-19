"""End-to-end tests of the workers against real Kafka and PostgreSQL started in Docker."""

from __future__ import annotations

import json
import os
import re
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
from pipeline.classifiers.llm import LLMClassifier
from pipeline.config import Settings
from pipeline.embeddings import EMBEDDING_DIM, Embedder, Embeddings
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_DLQ,
    TOPIC_NEEDS_LLM,
    TOPIC_RAW,
    TOPIC_RETRY,
    TOPIC_REVIEW,
    commit,
    decode,
    make_consumer,
    make_producer,
    send,
)
from pipeline.llm_client import LLMReply, OpenAIClient
from pipeline.schemas import (
    BaselineGuess,
    ClassifiedEvent,
    ComplaintMessage,
    FailedMessage,
    NeedsLLMMessage,
    ReviewMessage,
)
from scripts import train_baseline as tb
from workers import baseline_worker, common, llm_worker, retry_worker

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
        assert common.schedule_retry(baseline, producer, message, failure.value, settings)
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


# The LLM worker, with real Kafka and Postgres. OpenAI and Redis are replaced by fakes,
# so these tests cost nothing and need no API key.

ALLOWED_ISSUES = {product: [issue] for product, issue in PAIRS}


class FakeLLMClient:
    """Always chooses the Credit card / Fees or interest option, as JSON like the OpenAI client returns."""

    model = "gpt-6-luna"

    def __init__(self, confidence: float):
        self.confidence = confidence

    def complete(self, system, user, schema_name, schema) -> LLMReply:
        choice = re.search(r"^(\d+)\. product: Credit card \| issue: Fees or interest$", user, re.MULTILINE)
        text = json.dumps(
            {
                "choice": int(choice.group(1)),
                "urgency": "medium",
                "urgency_reason": "A fee was charged twice, but no money is at immediate risk.",
                "summary": "The customer was charged the annual fee twice.",
                "confidence": self.confidence,
            }
        )

        return LLMReply(text=text, input_tokens=2700, output_tokens=110)


class FakeEmbedder:
    def embed(self, texts: list[str]) -> Embeddings:
        return Embeddings(vectors=[[0.1] * EMBEDDING_DIM for _ in texts], tokens=300)


class FakeCache:
    def get(self, model, narrative, allowed_issues):
        return None

    def save(self, model, narrative, answer):
        pass


class FakeCounter:
    def count(self) -> int:
        return 0

    def add_call(self) -> None:
        pass


def llm_classifier(conn, client, embedder) -> LLMClassifier:
    # The nearest-example lookup runs against the real training_examples table
    return LLMClassifier(
        client, embedder, lambda embedding: db.similar_examples(conn, embedding, 5), ALLOWED_ISSUES
    )


def handle_needs_llm(settings: Settings, conn, classifier: LLMClassifier) -> tuple[str, str]:
    """Save a complaint, put it on complaints.needs_llm, and run the LLM worker on it.

    Returns the complaint ID and the worker's outcome.
    """

    complaint = new_complaint()
    db.insert_complaint(conn, complaint)

    guess = BaselineGuess(
        product="Credit card",
        product_confidence=0.70,
        issue="Fees or interest",
        issue_confidence=0.40,
        model_version="baseline-v1",
    )
    needs = NeedsLLMMessage(**complaint.model_dump(), baseline=guess)

    producer = make_producer(settings)
    send(producer, TOPIC_NEEDS_LLM, complaint.complaint_id, needs)

    message = poll_for(new_consumer(settings, TOPIC_NEEDS_LLM), complaint.complaint_id)
    assert message is not None, "the complaint never arrived on complaints.needs_llm"

    outcome = llm_worker.handle(message, classifier, FakeCache(), FakeCounter(), conn, producer, settings)

    return complaint.complaint_id, outcome


def test_llm_answer_is_saved_with_its_cost_and_announced(settings, conn):
    classifier = llm_classifier(conn, FakeLLMClient(confidence=0.90), FakeEmbedder())

    complaint_id, outcome = handle_needs_llm(settings, conn, classifier)

    assert outcome == "llm"
    result = db.get_result(conn, complaint_id)
    assert (result.decided_by, result.status) == ("llm", "done")
    assert (result.input_tokens, result.output_tokens) == (2700, 110)
    assert result.cost_usd > 0
    assert result.latency_ms is not None

    announced = poll_for(new_consumer(settings, TOPIC_CLASSIFIED), complaint_id)
    assert decode(announced, ClassifiedEvent).result.decided_by == "llm"


def test_unsure_llm_answer_is_saved_and_sent_to_review(settings, conn):
    classifier = llm_classifier(conn, FakeLLMClient(confidence=0.30), FakeEmbedder())

    complaint_id, outcome = handle_needs_llm(settings, conn, classifier)

    assert outcome == "review"
    assert db.get_result(conn, complaint_id).review_reason == "low_llm_confidence"

    review = poll_for(new_consumer(settings, TOPIC_REVIEW), complaint_id)
    assert review is not None, "no review message for the unsure answer"
    assert decode(review, ReviewMessage).llm.confidence == 0.30


def test_without_an_api_key_the_baseline_answer_goes_to_review(settings, conn):
    # The real client and embedder, with no key, so the unavailable path is the real one
    client = OpenAIClient(api_key=None, model="gpt-6-luna")
    classifier = llm_classifier(conn, client, Embedder(api_key=None))

    complaint_id, outcome = handle_needs_llm(settings, conn, classifier)

    assert outcome == "baseline_fallback"
    result = db.get_result(conn, complaint_id)
    assert (result.decided_by, result.status, result.review_reason) == (
        "baseline_fallback",
        "needs_review",
        "llm_unavailable",
    )
    assert result.product == "Credit card"

    review = poll_for(new_consumer(settings, TOPIC_REVIEW), complaint_id)
    assert review is not None, "no review message for the fallback"
    assert decode(review, ReviewMessage).llm is None
