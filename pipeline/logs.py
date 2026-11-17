"""Log output for the workers: readable text by default, or one JSON object per line.

JSON is for log platforms, which can then search and filter on each field.
Set LOG_FORMAT=json to turn it on.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Literal

# Attributes every log record has; anything else on a record was added with `extra=`
STANDARD_ATTRIBUTES = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

TEXT_FORMAT = "%(asctime)s %(levelname)s %(message)s"

# Libraries that log every HTTP request at INFO; only their warnings and errors are kept
QUIET_LOGGERS = ["httpx2"]


class JsonFormatter(logging.Formatter):
    """Writes each log record as one JSON line, including any fields passed with `extra=`."""

    def __init__(self, worker: str):
        super().__init__()
        self.worker = worker

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "worker": self.worker,
            "message": record.getMessage(),
        }
        entry.update(
            {key: value for key, value in vars(record).items() if key not in STANDARD_ATTRIBUTES}
        )

        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)

        return json.dumps(entry, default=str)


def setup_logging(worker: str, log_format: Literal["text", "json"] = "text") -> None:
    """Send all log output to the terminal in the chosen format. Call once, at startup."""

    handler = logging.StreamHandler()
    if log_format == "json":
        handler.setFormatter(JsonFormatter(worker))
    else:
        handler.setFormatter(logging.Formatter(TEXT_FORMAT))

    # force replaces any handlers set up earlier, so this always wins
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)

    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def log_processed(
    log: logging.Logger, complaint_id: str, outcome: str, started: float, attempt: int | None
) -> None:
    """Log the one line written for every message a worker finishes with.

    `started` is the time.monotonic() reading taken when the worker picked the message up.
    """

    latency_ms = round((time.monotonic() - started) * 1000)
    fields = {
        "complaint_id": complaint_id,
        "outcome": outcome,
        "latency_ms": latency_ms,
        "attempt": attempt,
    }

    log.info(
        "%s -> %s (%d ms, attempt %s)", complaint_id, outcome, latency_ms, attempt, extra=fields
    )
