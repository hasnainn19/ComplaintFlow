"""Real CFPB complaints the demo sends through the pipeline, written by scripts/make_samples.py."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pipeline.schemas import ComplaintMessage

SAMPLES_FILE = Path(__file__).parents[1] / "data" / "samples.json"


@lru_cache
def load_samples() -> list[dict[str, Any]]:
    """Each sample's narrative, company and state, and its true CFPB product and issue."""

    return json.loads(SAMPLES_FILE.read_text(encoding="utf-8"))


def sample_complaint(
    source: Literal["sample", "feed"], pool: list[dict[str, Any]] | None = None
) -> tuple[ComplaintMessage, dict[str, Any]]:
    """A random sample, from `pool` if given, as a new complaint with its own ID, and the sample it came from."""

    sample = random.choice(pool or load_samples())
    now = datetime.now(timezone.utc)

    complaint = ComplaintMessage(
        complaint_id=f"{source}-{uuid4().hex}",
        narrative=sample["narrative"],
        date_received=now.date(),
        company=sample["company"],
        state=sample["state"],
        source=source,
        enqueued_at=now,
    )

    return complaint, sample
