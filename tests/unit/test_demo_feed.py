"""Unit tests for workers/demo_feed.py and the samples it sends."""

from __future__ import annotations

from pipeline import samples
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

    first, _ = samples.sample_complaint("feed")
    second, sample = samples.sample_complaint("feed")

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
