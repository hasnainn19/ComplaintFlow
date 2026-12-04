"""Unit tests for workers/demo_feed.py and the samples it sends."""

from __future__ import annotations

import pytest

from pipeline import samples
from pipeline.config import Settings
from pipeline.db import narrative_hash
from pipeline.schemas import ComplaintMessage
from workers import demo_feed

SAMPLE = {
    "narrative": "I was charged a late fee even though I paid on time.",
    "company": "EXAMPLE BANK",
    "state": None,
    "product": "Credit card",
    "issue": "Fees or interest",
}


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0


def test_each_sample_becomes_a_new_complaint(monkeypatch):
    monkeypatch.setattr(samples, "load_samples", lambda: [SAMPLE])

    first, _ = samples.sample_complaint()
    second, sample = samples.sample_complaint()

    assert first.complaint_id != second.complaint_id
    assert second.complaint_id.startswith("feed-")
    assert (second.source, second.narrative, second.state) == ("feed", SAMPLE["narrative"], None)
    assert sample == SAMPLE


def test_the_feed_saves_a_sample_with_its_labels_and_sends_it(monkeypatch):
    monkeypatch.setattr(samples, "load_samples", lambda: [SAMPLE])
    saved = []
    monkeypatch.setattr(
        demo_feed, "insert_complaint", lambda conn, complaint, **labels: saved.append((complaint, labels))
    )
    producer = FakeProducer()

    complaint_id = demo_feed.feed_once(None, producer)

    [(complaint, labels)] = saved
    assert (complaint.complaint_id, complaint.source) == (complaint_id, "feed")
    assert labels == {"true_product": "Credit card", "true_issue": "Fees or interest"}

    [(topic, key, value)] = producer.sent
    assert (topic, key) == ("complaints.raw", complaint_id.encode())
    assert ComplaintMessage.model_validate_json(value).complaint_id == complaint_id


OTHER = {**SAMPLE, "narrative": "My card was declined abroad even though I had told the bank I was travelling."}


def test_the_feed_chooses_from_every_sample_while_under_half_the_daily_calls():
    assert demo_feed.feed_pool([SAMPLE, OTHER], calls_today=249, daily_cap=500, summarised=set()) == [SAMPLE, OTHER]


def test_past_half_the_daily_calls_the_feed_sends_only_samples_with_a_summary():
    summarised = {narrative_hash(SAMPLE["narrative"])}

    assert demo_feed.feed_pool([SAMPLE, OTHER], calls_today=250, daily_cap=500, summarised=summarised) == [SAMPLE]


def test_with_no_summaries_yet_the_feed_still_sends_something():
    assert demo_feed.feed_pool([SAMPLE, OTHER], calls_today=400, daily_cap=500, summarised=set()) == [SAMPLE, OTHER]


def test_a_sample_comes_from_the_given_pool():
    _, sample = samples.sample_complaint([OTHER])

    assert sample == OTHER


def test_the_interval_is_random_within_the_settings_bounds():
    settings = Settings(_env_file=None, feed_min_interval_seconds=15, feed_max_interval_seconds=120)

    intervals = [demo_feed.next_interval(settings) for _ in range(200)]

    assert all(15 <= seconds <= 120 for seconds in intervals)
    assert len(set(intervals)) > 1


def test_a_minimum_interval_above_the_maximum_is_rejected():
    with pytest.raises(ValueError, match="FEED_MIN_INTERVAL_SECONDS"):
        Settings(_env_file=None, feed_min_interval_seconds=200, feed_max_interval_seconds=120)
