"""GET /stream: the pipeline's events as they happen, as Server-Sent Events."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from api.live import EventHub, HubFull, LiveEvent

router = APIRouter()


def get_hub(request: Request) -> EventHub:
    """Endpoints ask for the hub through this, so tests can swap in their own."""

    return request.app.state.hub


async def get_subscription(
    hub: EventHub = Depends(get_hub),
) -> AsyncIterator[asyncio.Queue[LiveEvent]]:
    """A queue of events for one browser, removed when it disconnects.

    Taken before the stream starts, so a full hub can still answer with 503.
    """

    try:
        queue = hub.subscribe()
    except HubFull:
        raise HTTPException(status_code=503, detail="Too many open streams, please try again later")

    try:
        yield queue
    finally:
        hub.unsubscribe(queue)


@router.get(
    "/stream",
    response_class=EventSourceResponse,
    responses={503: {"description": "Too many browsers are connected"}},
)
async def stream(
    queue: asyncio.Queue[LiveEvent] = Depends(get_subscription),
) -> AsyncIterable[ServerSentEvent]:
    """Each complaint's progress as it happens: received, classified or review, enriched, and reviewed.

    Starts with new events only; load GET /complaints/recent first for what has already happened.
    An event can arrive more than once (a retried message is announced again), so apply each by
    complaint ID.
    """

    while True:
        event = await queue.get()
        yield ServerSentEvent(event=event.name, data=event.data)
