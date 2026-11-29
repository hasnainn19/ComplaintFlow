"""Send a real complaint through the pipeline at a steady interval, so the demo site always shows activity.

Usage (from the project root, with Docker running):
    uv run python -m workers.demo_feed

Each time, picks a random complaint from data/samples.json, saves it as a new
complaint with source "feed" and its true CFPB labels, and sends it to complaints.raw.
Once an hour, deletes feed complaints older than FEED_RETENTION_DAYS, so the
database does not keep growing. Repeated text reuses its earlier summary, so after
the first pass through the samples the feed makes no LLM calls.
"""

from __future__ import annotations

import logging
import time

import psycopg
from confluent_kafka import Producer

from pipeline.config import Settings, get_settings
from pipeline.db import connect, delete_old_feed, insert_complaint
from pipeline.kafka import TOPIC_RAW, make_producer, send
from pipeline.logs import setup_logging
from pipeline.samples import sample_complaint
from pipeline.shutdown import StopRequest
from workers.common import reconnect

NAME = "demo-feed"
CLEANUP_EVERY_SECONDS = 3600

log = logging.getLogger("demo_feed")


def feed_once(conn: psycopg.Connection, producer: Producer) -> str:
    """Save and send one random sample as a new complaint. Returns its ID."""

    complaint, sample = sample_complaint("feed")

    insert_complaint(conn, complaint, true_product=sample["product"], true_issue=sample["issue"])
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    return complaint.complaint_id


def wait(stop: StopRequest, seconds: float) -> None:
    """Sleep, waking early if asked to stop, so stopping never waits a full interval."""

    deadline = time.monotonic() + seconds
    while not stop.requested and time.monotonic() < deadline:
        time.sleep(min(0.5, deadline - time.monotonic()))


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    conn = connect(settings)
    producer = make_producer(settings)
    log.info("Sending a sample every %s s", settings.feed_interval_seconds)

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

                log.info("Sent %s", feed_once(conn, producer))
            except Exception:
                # Postgres or Kafka is down; the next complaint tries again
                log.exception("Could not send a complaint")

            wait(stop, settings.feed_interval_seconds)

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
