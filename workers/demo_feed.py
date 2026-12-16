"""Send a real complaint through the pipeline at random intervals, so the demo site always shows activity.

Usage (from the project root, with Docker running):
    uv run python -m workers.demo_feed

Each time, picks a random complaint from data/samples.json, saves it as a new
complaint with source "feed" and its true CFPB labels, and sends it to complaints.raw.
Once an hour, deletes feed complaints older than FEED_RETENTION_DAYS, so the
database does not keep growing; complaints a person has reviewed are kept. Repeated text reuses its earlier summary, so a
sample costs an LLM call only while no summary of its text is kept. Once the feed
and visitors have used half the day's LLM calls, it sends only samples that
already have a summary, so visitors keep the rest.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import psycopg
from confluent_kafka import Producer

from pipeline.config import Settings, get_settings
from pipeline.db import (
    connect,
    delete_old_feed,
    insert_complaint,
    llm_calls_today,
    narrative_hash,
    summarised_texts,
)
from pipeline.kafka import TOPIC_RAW, make_producer, send
from pipeline.logs import setup_logging
from pipeline.samples import load_samples, sample_complaint
from pipeline.shutdown import StopRequest
from workers.common import reconnect

NAME = "demo-feed"
CLEANUP_EVERY_SECONDS = 3600

# Past this share of the day's LLM calls, the feed sends only samples that cost no call
FEED_LLM_CALL_SHARE = 0.5

log = logging.getLogger("demo_feed")


def feed_pool(
    samples: list[dict[str, Any]], calls_today: int, daily_cap: int, summarised: set[str]
) -> list[dict[str, Any]]:
    """The samples to choose from: all of them while under the feed's share of the day's LLM calls,
    then only those with a summary to reuse, or all of them again if none has one yet."""

    if calls_today < daily_cap * FEED_LLM_CALL_SHARE:
        return samples

    reusable = [sample for sample in samples if narrative_hash(sample["narrative"]) in summarised]

    return reusable or samples


def choose_pool(conn: psycopg.Connection, settings: Settings) -> list[dict[str, Any]]:
    """The samples the feed may send next, given the LLM calls already made today."""

    samples = load_samples()
    calls = llm_calls_today(conn)

    # The summaries only matter once past the feed's share, so they are only looked up then
    summarised = set()
    if calls >= settings.llm_daily_cap * FEED_LLM_CALL_SHARE:
        summarised = summarised_texts(conn, [narrative_hash(sample["narrative"]) for sample in samples])

    return feed_pool(samples, calls, settings.llm_daily_cap, summarised)


def feed_once(conn: psycopg.Connection, producer: Producer, pool: list[dict[str, Any]] | None = None) -> str:
    """Save and send one random sample, from `pool` if given, as a new complaint. Returns its ID."""

    complaint, sample = sample_complaint(pool)

    insert_complaint(conn, complaint, true_product=sample["product"], true_issue=sample["issue"])
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    return complaint.complaint_id


def next_interval(settings: Settings) -> float:
    """Seconds until the next sample, drawn at random so complaints do not arrive on a fixed beat."""

    return random.uniform(settings.feed_min_interval_seconds, settings.feed_max_interval_seconds)


def wait(stop: StopRequest, seconds: float) -> None:
    """Sleep, waking early if asked to stop, so stopping never waits a full interval."""

    deadline = time.monotonic() + seconds
    while not stop.requested and time.monotonic() < deadline:
        time.sleep(min(0.5, deadline - time.monotonic()))


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    conn = connect(settings)
    producer = make_producer(settings)
    log.info(
        "Sending a sample every %s to %s s",
        settings.feed_min_interval_seconds,
        settings.feed_max_interval_seconds,
    )

    stop = StopRequest()
    next_cleanup = time.monotonic()

    try:
        while not stop.requested:
            if conn.broken or conn.closed:
                conn = reconnect(conn, settings)

            try:
                if time.monotonic() >= next_cleanup:
                    days = settings.feed_retention_days
                    log.info("Deleted %s feed complaints older than %s days", delete_old_feed(conn, days), days)
                    next_cleanup = time.monotonic() + CLEANUP_EVERY_SECONDS

                log.info("Sent %s", feed_once(conn, producer, choose_pool(conn, settings)))
            except Exception:
                # Postgres or Kafka is down; the next complaint tries again
                log.exception("Could not send a complaint")

            wait(stop, next_interval(settings))

    except KeyboardInterrupt:
        log.info("Stopping immediately")

    finally:
        producer.flush(10)
        conn.close()
        log.info("Stopped")


def main() -> None:
    setup_logging(NAME, get_settings().log_format)
    run()


if __name__ == "__main__":
    main()
