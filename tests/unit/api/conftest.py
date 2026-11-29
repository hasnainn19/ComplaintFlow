"""A test client for the API with fakes in place of Kafka and Postgres."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import dependencies, main
from api.rate_limit import RateLimiter, get_try_it_limiter
from api.routes import auth, complaints, health, review, stats

# The product-issue pairs the fake classifier can give
PAIRS = [("Credit card", "Fees or interest"), ("Credit card", "Closing your account"), ("Mortgage", "Payoff")]


class FakeProducer:
    def __init__(self, kafka_up: bool = True):
        self.kafka_up = kafka_up
        self.sent = []

    def list_topics(self, timeout):
        if not self.kafka_up:
            raise RuntimeError("no broker answered")

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        on_delivery(None if self.kafka_up else "broker unavailable", None)

    def flush(self, timeout):
        return 0


class FakeApp:
    """The test client plus the fakes behind it, so tests can set up and inspect data."""

    def __init__(self, client: TestClient, producer: FakeProducer, saved: list):
        self.client = client
        self.producer = producer
        self.saved = saved
        self.labels = {}
        self.complaints = {}
        self.results = {}
        self.enrichments = {}
        self.recent = []
        self.recent_queries = []
        self.queue = []
        self.reviews = []
        self.stats = {}


@pytest.fixture
def make_app(monkeypatch):
    """Build a test client with Postgres and Kafka each either up or down."""

    def build(postgres_up: bool = True, kafka_up: bool = True, try_it_limit: int = 10) -> FakeApp:
        producer = FakeProducer(kafka_up)
        saved = []
        limiter = RateLimiter(try_it_limit, window_seconds=3600)

        def check_postgres():
            if not postgres_up:
                raise RuntimeError("connection refused")

        monkeypatch.setattr(health, "check_postgres", check_postgres)

        main.app.dependency_overrides[dependencies.get_producer] = lambda: producer
        main.app.dependency_overrides[dependencies.get_conn] = lambda: None
        main.app.dependency_overrides[get_try_it_limiter] = lambda: limiter
        login_limiter = RateLimiter(auth.LOGIN_ATTEMPTS, auth.LOGIN_WINDOW_SECONDS)
        main.app.dependency_overrides[auth.get_login_limiter] = lambda: login_limiter

        app = FakeApp(TestClient(main.app), producer, saved)

        def insert_complaint(conn, complaint, true_product=None, true_issue=None):
            saved.append(complaint)
            app.labels[complaint.complaint_id] = (true_product, true_issue)

        monkeypatch.setattr(complaints, "insert_complaint", insert_complaint)
        monkeypatch.setattr(complaints, "get_complaint", lambda conn, cid: app.complaints.get(cid))
        monkeypatch.setattr(complaints, "get_result", lambda conn, cid: app.results.get(cid))
        monkeypatch.setattr(complaints, "get_enrichment", lambda conn, cid: app.enrichments.get(cid))
        def recent_complaints(conn, limit, offset=0, show="all"):
            app.recent_queries.append((limit, offset, show))
            return app.recent[offset : offset + limit]

        monkeypatch.setattr(complaints, "recent_complaints", recent_complaints)
        monkeypatch.setattr(complaints, "recent_complaints_count", lambda conn, show="all": len(app.recent))
        monkeypatch.setattr(stats, "pipeline_stats", lambda conn: app.stats)
        monkeypatch.setattr(
            review, "review_queue", lambda conn, limit, offset: app.queue[offset : offset + limit]
        )
        monkeypatch.setattr(review, "review_queue_size", lambda conn: len(app.queue))
        monkeypatch.setattr(review, "get_result", lambda conn, cid: app.results.get(cid))
        monkeypatch.setattr(review, "allowed_pairs", lambda: PAIRS)

        def record_review(conn, complaint_id, product, issue, reviewer):
            result = app.results.get(complaint_id)
            if result is None or result.status != "needs_review":
                return None

            action = "confirmed" if (result.product, result.issue) == (product, issue) else "corrected"
            decision = {"product": product, "issue": issue, "decided_by": "human", "status": "done"}
            decided = result.model_copy(update=decision)
            app.results[complaint_id] = decided
            app.reviews.append((complaint_id, reviewer, action))

            return decided, action

        monkeypatch.setattr(review, "record_review", record_review)

        return app

    yield build

    main.app.dependency_overrides.clear()
