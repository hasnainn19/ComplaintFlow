"""Feed real CFPB complaints into the pipeline at a steady rate, as if they were arriving live.

Usage (from the project root, with Docker running):
    uv run python -m scripts.replay --limit 100
    uv run python -m scripts.replay --rate 20

Reads data/processed/test.parquet (complaints the model never saw in training),
saves each complaint with its true CFPB product and issue so results can be
checked later, and sends it to complaints.raw. Complaints already in the
database are skipped, so running it again continues where it left off.
Stop it with Ctrl+C.
"""

from __future__ import annotations

import argparse
import math
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import psycopg
from confluent_kafka import Producer

from pipeline.config import get_settings
from pipeline.db import connect, insert_complaint
from pipeline.kafka import TOPIC_RAW, make_producer, send
from pipeline.schemas import ComplaintMessage

DEFAULT_FILE = Path("data/processed/test.parquet")


def missing(value: Any) -> bool:
    """True for None, the NaN/NaT pandas uses for empty cells, and blank text."""

    if isinstance(value, str):
        return not value.strip()

    return value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NaT


def to_message(row: dict[str, Any]) -> ComplaintMessage:
    """Turn one row of the prepared data into the message the pipeline expects."""

    return ComplaintMessage(
        complaint_id=str(row["complaint_id"]),
        narrative=row["narrative"],
        date_received=(
            None if missing(row["date_received"]) else pd.Timestamp(row["date_received"]).date()
        ),
        company=None if missing(row["company"]) else row["company"],
        state=None if missing(row["state"]) else row["state"],
        # Parquet hands lists back as numpy arrays
        tags=[] if missing(row["tags"]) else list(row["tags"]),
        source="replay",
        enqueued_at=datetime.now(timezone.utc),
    )


def replay(
    rows: list[dict[str, Any]],
    conn: psycopg.Connection,
    producer: Producer,
    rate: float,
    limit: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[int, int]:
    """Save and send complaints at `rate` per second. Returns (sent, skipped)."""

    interval = 1.0 / rate
    next_send = clock()
    sent = skipped = 0

    for row in rows:
        if limit is not None and sent >= limit:
            break

        complaint = to_message(row)

        # Labels are stored here because messages don't carry them. If the complaint
        # is already saved, an earlier run sent it, so skip it
        if not insert_complaint(conn, complaint, true_product=row["product"], true_issue=row["issue"]):
            skipped += 1
            continue

        send(producer, TOPIC_RAW, complaint.complaint_id, complaint)
        sent += 1

        if sent % 100 == 0:
            print(f"  sent {sent:,}")

        # Pace against a fixed schedule, so time spent saving and sending doesn't slow the rate
        next_send += interval
        wait = next_send - clock()
        if wait > 0:
            sleep(wait)

    return sent, skipped


def main() -> None:
    settings = get_settings()

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--limit", type=int, default=None, help="stop after sending this many")
    parser.add_argument(
        "--rate", type=float, default=settings.replay_rate_per_second, help="complaints per second"
    )
    args = parser.parse_args()

    # Oldest first, as they would have arrived
    df = pd.read_parquet(args.file).sort_values(["date_received", "complaint_id"])
    rows = df.to_dict("records")

    conn = connect(settings)
    producer = make_producer(settings)
    print(f"Replaying {len(rows):,} complaints from {args.file} at {args.rate}/s...")

    started = time.monotonic()
    try:
        sent, skipped = replay(rows, conn, producer, args.rate, args.limit)
    except KeyboardInterrupt:
        print("Stopped")
        return
    finally:
        conn.close()

    print(f"Sent {sent:,}, skipped {skipped:,} already in the database, in {time.monotonic() - started:.0f}s")


if __name__ == "__main__":
    main()
