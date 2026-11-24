"""Unit tests for turning Kafka messages into live events and passing them to each browser."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from api import main
from api.live import EventHub, HubFull, LiveEvent, ReceivedOut, to_live_event
from api.routes.stream import get_hub, stream
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, EnrichedEvent

from factories import NARRATIVE, make_enrichment, make_result


def raw_message(narrative: str = NARRATIVE) -> bytes:
    complaint = ComplaintMessage(
        complaint_id="8123456",
        narrative=narrative,
        source="sample",
        enqueued_at=datetime(2026, 11, 24, 8, 0, tzinfo=timezone.utc),
    )

    return complaint.model_dump_json().encode()


def classified_message(status: str = "done", event: str = "created") -> bytes:
    message = ClassifiedEvent(complaint_id="8123456", event=event, result=make_result(status))

    return message.model_dump_json().encode()


def test_a_new_complaint_is_received_with_a_preview():
    event = to_live_event("complaints.raw", raw_message("x" * 1000))

    assert event.name == "received"
    assert (event.data.complaint_id, event.data.source) == ("8123456", "sample")
    assert len(event.data.narrative_preview) == 280


@pytest.mark.parametrize(
    ("status", "kind", "expected"),
    [("done", "created", "classified"), ("needs_review", "created", "review"), ("done", "reviewed", "reviewed")],
)
def test_each_classification_gets_its_own_event_name(status, kind, expected):
    event = to_live_event("complaints.classified", classified_message(status, kind))

    assert event.name == expected
    assert event.data.status == status
    assert "model_version" not in event.data.result.model_dump()


def test_an_enrichment_leaves_out_its_cost():
    message = EnrichedEvent(complaint_id="8123456", enrichment=make_enrichment()).model_dump_json().encode()

    event = to_live_event("complaints.enriched", message)

    assert event.name == "enriched"
    assert event.data.enrichment.urgency == "medium"
    assert "cost_usd" not in event.data.enrichment.model_dump()


def test_malformed_messages_and_other_topics_are_skipped():
    assert to_live_event("complaints.raw", b"not json") is None
    assert to_live_event("complaints.dlq", raw_message()) is None


def received(complaint_id: str = "8123456") -> LiveEvent:
    data = ReceivedOut(
        complaint_id=complaint_id, source="api", narrative_preview=NARRATIVE, received_at=datetime.now(timezone.utc)
    )

    return LiveEvent("received", data)


def test_every_subscriber_gets_each_event():
    async def scenario():
        hub = EventHub()
        first, second = hub.subscribe(), hub.subscribe()

        hub.publish(received())

        return await asyncio.wait_for(first.get(), 1), await asyncio.wait_for(second.get(), 1)

    first, second = asyncio.run(scenario())

    assert first.data.complaint_id == second.data.complaint_id == "8123456"


def test_events_can_be_published_from_another_thread():
    async def scenario():
        hub = EventHub()
        queue = hub.subscribe()

        await asyncio.to_thread(hub.publish, received())

        return await asyncio.wait_for(queue.get(), 1)

    assert asyncio.run(scenario()).name == "received"


def test_a_subscriber_that_falls_behind_misses_events_instead_of_blocking():
    async def scenario():
        hub = EventHub(queue_size=2)
        queue = hub.subscribe()

        for complaint_id in ["1", "2", "3"]:
            hub.publish(received(complaint_id))
        await asyncio.sleep(0)

        return [queue.get_nowait().data.complaint_id for _ in range(queue.qsize())]

    assert asyncio.run(scenario()) == ["1", "2"]


def test_unsubscribed_queues_get_nothing_more():
    async def scenario():
        hub = EventHub()
        queue = hub.subscribe()
        hub.unsubscribe(queue)

        hub.publish(received())
        await asyncio.sleep(0)

        return queue.qsize()

    assert asyncio.run(scenario()) == 0


def test_the_hub_refuses_subscribers_past_its_limit():
    async def scenario():
        hub = EventHub(max_subscribers=1)
        hub.subscribe()
        hub.subscribe()

    with pytest.raises(HubFull):
        asyncio.run(scenario())


def test_the_stream_sends_each_event_with_its_name():
    async def scenario():
        queue = asyncio.Queue()
        await queue.put(received())

        return await anext(stream(queue))

    sent = asyncio.run(scenario())

    assert sent.event == "received"
    assert sent.data.complaint_id == "8123456"


def test_the_stream_answers_503_when_too_many_browsers_are_connected(make_app):
    app = make_app()
    main.app.dependency_overrides[get_hub] = lambda: EventHub(max_subscribers=0)

    assert app.client.get("/stream").status_code == 503
