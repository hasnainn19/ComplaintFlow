"""Unit tests for scripts/replay.py, with fakes in place of Kafka and Postgres."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from pipeline.schemas import ComplaintMessage
from scripts import replay as rp


def make_row(complaint_id: int, **overrides) -> dict:
    row = {
        "complaint_id": complaint_id,
        "date_received": pd.Timestamp("2026-07-01"),
        "narrative": "I was charged a late fee even though I paid on time.",
        "product": "Credit card",
        "issue": "Fees or interest",
        "company": "EXAMPLE BANK",
        "state": "DE",
        "tags": np.array(["Servicemember"]),
    }
    row.update(overrides)

    return row


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0


class FakeClock:
    """A clock that only moves when the code under test sleeps."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def saved(monkeypatch):
    """Replaces insert_complaint; records what was saved and reports existing IDs as already saved."""

    saved = {}

    def fake_insert(conn, complaint, true_product=None, true_issue=None):
        if complaint.complaint_id in saved:
            return False
        saved[complaint.complaint_id] = (true_product, true_issue)
        return True

    monkeypatch.setattr(rp, "insert_complaint", fake_insert)

    return saved


def run(rows, saved, rate=5.0, limit=None):
    producer, clock = FakeProducer(), FakeClock()
    result = rp.replay(rows, None, producer, rate, limit, sleep=clock.sleep, clock=clock.time)

    return result, producer, clock


def test_to_message_converts_a_row():
    message = rp.to_message(make_row(8123456))

    assert message.complaint_id == "8123456"
    assert message.date_received == date(2026, 7, 1)
    assert message.tags == ["Servicemember"]
    assert message.source == "replay"


def test_to_message_turns_empty_cells_into_none():
    message = rp.to_message(make_row(1, company=float("nan"), state=None, date_received=pd.NaT, tags=None))

    assert (message.company, message.state, message.date_received, message.tags) == (None, None, None, [])


@pytest.mark.parametrize("blank", ["", "   "])
def test_to_message_turns_blank_text_into_none(blank):
    message = rp.to_message(make_row(1, company=blank, state=blank))

    assert (message.company, message.state) == (None, None)


def test_replay_saves_labels_and_sends_each_complaint(saved):
    (sent, skipped), producer, _ = run([make_row(1), make_row(2, product="Mortgage")], saved)

    assert (sent, skipped) == (2, 0)
    assert saved == {"1": ("Credit card", "Fees or interest"), "2": ("Mortgage", "Fees or interest")}
    assert [topic for topic, _, _ in producer.sent] == ["complaints.raw", "complaints.raw"]
    assert ComplaintMessage.model_validate_json(producer.sent[0][2]).complaint_id == "1"


def test_replay_keeps_a_steady_rate(saved):
    _, _, clock = run([make_row(i) for i in range(5)], saved, rate=5.0)

    assert clock.sleeps == pytest.approx([0.2] * 5)


def test_replay_skips_saved_complaints_and_stops_at_the_limit(saved):
    rows = [make_row(i) for i in range(10)]
    run(rows, saved, limit=3)

    (sent, skipped), producer, _ = run(rows, saved, limit=3)

    assert (sent, skipped) == (3, 3)
    assert [key for _, key, _ in producer.sent] == [b"3", b"4", b"5"]
