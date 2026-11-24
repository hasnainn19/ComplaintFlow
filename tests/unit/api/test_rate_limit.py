"""Unit tests for the per-client limit on submitting complaints."""

from __future__ import annotations

from api import rate_limit
from api.rate_limit import RateLimiter

NARRATIVE = "I was charged a late fee even though I paid on time."


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_requests_up_to_the_limit_are_allowed():
    limiter = RateLimiter(3, window_seconds=3600, clock=FakeClock())

    assert [limiter.check("1.2.3.4") for _ in range(3)] == [None, None, None]


def test_the_next_request_waits_until_the_oldest_leaves_the_window():
    clock = FakeClock()
    limiter = RateLimiter(2, window_seconds=3600, clock=clock)

    limiter.check("1.2.3.4")
    clock.now += 600
    limiter.check("1.2.3.4")
    clock.now += 600

    assert limiter.check("1.2.3.4") == 2400


def test_a_request_is_allowed_again_once_the_window_has_passed():
    clock = FakeClock()
    limiter = RateLimiter(1, window_seconds=3600, clock=clock)

    limiter.check("1.2.3.4")
    clock.now += 3600

    assert limiter.check("1.2.3.4") is None


def test_rejected_requests_do_not_count():
    clock = FakeClock()
    limiter = RateLimiter(1, window_seconds=3600, clock=clock)

    limiter.check("1.2.3.4")
    clock.now += 1800
    limiter.check("1.2.3.4")
    clock.now += 1800

    assert limiter.check("1.2.3.4") is None


def test_each_client_has_its_own_limit():
    limiter = RateLimiter(1, window_seconds=3600, clock=FakeClock())

    limiter.check("1.2.3.4")

    assert limiter.check("5.6.7.8") is None


def test_idle_clients_are_forgotten_once_too_many_are_tracked(monkeypatch):
    monkeypatch.setattr(rate_limit, "MAX_TRACKED_CLIENTS", 2)
    clock = FakeClock()
    limiter = RateLimiter(1, window_seconds=3600, clock=clock)

    for client in ["a", "b", "c"]:
        limiter.check(client)
    clock.now += 3600
    limiter.check("d")

    assert list(limiter.hits) == ["d"]


def test_submitting_too_often_returns_429_with_retry_after(make_app):
    app = make_app(try_it_limit=2)

    statuses = [app.client.post("/complaints", json={"narrative": NARRATIVE}).status_code for _ in range(2)]
    response = app.client.post("/complaints", json={"narrative": NARRATIVE})

    assert statuses == [202, 202]
    assert response.status_code == 429
    assert 3590 <= int(response.headers["retry-after"]) <= 3600
    assert len(app.saved) == 2
