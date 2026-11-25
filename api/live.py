"""Live pipeline events for the demo site: read from Kafka, passed on to every open /stream."""

from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import uuid4

from confluent_kafka import Consumer
from pydantic import BaseModel, ValidationError
from pydantic.json_schema import models_json_schema

from api.models import (
    NARRATIVE_PREVIEW_CHARS,
    EnrichmentOut,
    ResultOut,
    to_enrichment_out,
    to_result_out,
)
from pipeline.config import Settings, get_settings
from pipeline.kafka import TOPIC_CLASSIFIED, TOPIC_ENRICHED, TOPIC_RAW
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, EnrichedEvent

log = logging.getLogger("api")

EventName = Literal["received", "classified", "review", "enriched", "reviewed"]

# Events a browser has not taken yet; past this a slow browser misses events instead of holding memory
QUEUE_SIZE = 100
MAX_SUBSCRIBERS = 200


class ReceivedOut(BaseModel):
    """A complaint has entered the pipeline."""

    complaint_id: str
    source: str
    narrative_preview: str
    received_at: datetime


class ClassificationOut(BaseModel):
    """The classifier's answer (classified, or sent to review), or a reviewer's decision."""

    complaint_id: str
    status: Literal["done", "needs_review"]
    result: ResultOut


class EnrichedOut(BaseModel):
    """The LLM's summary and urgency have been saved."""

    complaint_id: str
    enrichment: EnrichmentOut


def add_live_event_schemas(schema: dict) -> dict:
    """Add the event models to an OpenAPI schema, so the site's generated types include them.

    FastAPI describes /stream only as a stream of events, since each event is sent as a
    ServerSentEvent, so the models its data takes are added here by hand.
    """

    models = [(model, "serialization") for model in (ReceivedOut, ClassificationOut, EnrichedOut)]
    _, definitions = models_json_schema(models, ref_template="#/components/schemas/{model}")

    for name, definition in definitions["$defs"].items():
        schema["components"]["schemas"].setdefault(name, definition)

    return schema


@dataclass(frozen=True)
class LiveEvent:
    name: EventName
    data: ReceivedOut | ClassificationOut | EnrichedOut


def to_live_event(topic: str, value: bytes) -> LiveEvent | None:
    """The event for one Kafka message, with internal fields left out, or None if it is not one to show."""

    try:
        if topic == TOPIC_RAW:
            complaint = ComplaintMessage.model_validate_json(value)
            return LiveEvent(
                "received",
                ReceivedOut(
                    complaint_id=complaint.complaint_id,
                    source=complaint.source,
                    narrative_preview=complaint.narrative[:NARRATIVE_PREVIEW_CHARS],
                    received_at=complaint.enqueued_at,
                ),
            )

        if topic == TOPIC_CLASSIFIED:
            event = ClassifiedEvent.model_validate_json(value)
            if event.event == "reviewed":
                name = "reviewed"
            else:
                name = "review" if event.result.status == "needs_review" else "classified"

            return LiveEvent(
                name,
                ClassificationOut(
                    complaint_id=event.complaint_id,
                    status=event.result.status,
                    result=to_result_out(event.result),
                ),
            )

        if topic == TOPIC_ENRICHED:
            event = EnrichedEvent.model_validate_json(value)
            return LiveEvent(
                "enriched",
                EnrichedOut(complaint_id=event.complaint_id, enrichment=to_enrichment_out(event.enrichment)),
            )

    except ValidationError:
        # The workers deal with malformed messages; the live view just skips them
        log.warning("Skipping a malformed message on %s", topic)

    return None


class HubFull(Exception):
    pass


class EventHub:
    """Passes each event to every subscriber.

    publish() can be called from any thread: each event is handed to a subscriber's
    own event loop, since asyncio queues are not safe to use across threads.
    """

    def __init__(self, max_subscribers: int = MAX_SUBSCRIBERS, queue_size: int = QUEUE_SIZE):
        self.max_subscribers = max_subscribers
        self.queue_size = queue_size

        self.subscribers: dict[asyncio.Queue[LiveEvent], asyncio.AbstractEventLoop] = {}
        self.lock = threading.Lock()

    def subscribe(self) -> asyncio.Queue[LiveEvent]:
        """A queue that receives every event from now on. Call from inside an event loop."""

        queue: asyncio.Queue[LiveEvent] = asyncio.Queue(self.queue_size)

        with self.lock:
            if len(self.subscribers) >= self.max_subscribers:
                raise HubFull
            self.subscribers[queue] = asyncio.get_running_loop()

        return queue

    def unsubscribe(self, queue: asyncio.Queue[LiveEvent]) -> None:
        with self.lock:
            self.subscribers.pop(queue, None)

    def publish(self, event: LiveEvent) -> None:
        with self.lock:
            subscribers = list(self.subscribers.items())

        for queue, loop in subscribers:
            loop.call_soon_threadsafe(put_or_drop, queue, event)


def put_or_drop(queue: asyncio.Queue[LiveEvent], event: LiveEvent) -> None:
    # A browser that has fallen this far behind misses the event rather than slowing the others
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        pass


class EventRelay:
    """Reads the pipeline's topics in a background thread and publishes each event to the hub.

    Each API process reads every event in its own consumer group, starting from new
    messages only: the site loads current state from GET /complaints/recent, then
    applies events. Nothing is committed, since nothing needs to be resumed.
    """

    def __init__(self, hub: EventHub, settings: Settings | None = None):
        self.hub = hub
        self.settings = settings or get_settings()

        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.run, name="event-relay", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        self.thread.join(timeout=5)

    def run(self) -> None:
        consumer = Consumer(
            {
                "bootstrap.servers": self.settings.kafka_bootstrap_servers,
                "group.id": f"api-stream-{uuid4().hex}",
                "enable.auto.commit": False,
                "auto.offset.reset": "latest",
            }
        )
        consumer.subscribe([TOPIC_RAW, TOPIC_CLASSIFIED, TOPIC_ENRICHED])

        try:
            while not self.stopping.is_set():
                message = consumer.poll(1.0)
                if message is None:
                    continue

                if message.error():
                    log.error("Kafka error in the event relay: %s", message.error())
                    continue

                event = to_live_event(message.topic(), message.value())
                if event is not None:
                    self.hub.publish(event)
        finally:
            consumer.close()
