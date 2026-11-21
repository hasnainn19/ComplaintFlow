"""Unit tests for pipeline/logs.py."""

from __future__ import annotations

import json
import logging
import sys
import time

import pytest

from pipeline.logs import JsonFormatter, log_processed, setup_logging


def make_record(**extra) -> logging.LogRecord:
    record = logging.makeLogRecord(
        {"name": "test", "levelname": "INFO", "msg": "%s -> %s", "args": ("8123456", "needs_llm")}
    )
    record.__dict__.update(extra)

    return record


def test_json_line_has_the_standard_fields():
    entry = json.loads(JsonFormatter("classifier-worker").format(make_record()))

    assert entry["level"] == "INFO"
    assert entry["worker"] == "classifier-worker"
    assert entry["message"] == "8123456 -> needs_llm"
    assert entry["time"].endswith("+00:00")


def test_json_line_includes_extra_fields():
    record = make_record(complaint_id="8123456", outcome="needs_llm", latency_ms=58, attempt=1)

    entry = json.loads(JsonFormatter("classifier-worker").format(record))

    assert (entry["complaint_id"], entry["outcome"], entry["latency_ms"], entry["attempt"]) == (
        "8123456",
        "needs_llm",
        58,
        1,
    )


def test_json_line_includes_the_traceback_of_an_error():
    try:
        raise ValueError("database down")
    except ValueError:
        record = make_record()
        record.exc_info = sys.exc_info()

    entry = json.loads(JsonFormatter("classifier-worker").format(record))

    assert "ValueError: database down" in entry["error"]


@pytest.fixture
def restore_logging():
    """Put back pytest's own log handlers after a test changes them."""

    handlers, level = logging.root.handlers[:], logging.root.level
    yield
    logging.root.handlers[:] = handlers
    logging.root.setLevel(level)


@pytest.mark.parametrize(
    ("log_format", "formatter_type"), [("json", JsonFormatter), ("text", logging.Formatter)]
)
def test_setup_logging_uses_the_chosen_format(restore_logging, log_format, formatter_type):
    setup_logging("classifier-worker", log_format)

    [handler] = logging.root.handlers
    assert type(handler.formatter) is formatter_type


def test_http_request_lines_are_hidden_but_warnings_are_kept(restore_logging):
    setup_logging("llm-worker")

    http_logger = logging.getLogger("httpx2")
    assert not http_logger.isEnabledFor(logging.INFO)
    assert http_logger.isEnabledFor(logging.WARNING)


def test_log_processed_writes_one_line_with_the_message_fields(caplog):
    caplog.set_level(logging.INFO)

    log_processed(logging.getLogger("test"), "8123456", "needs_llm", time.monotonic(), attempt=1)

    [record] = caplog.records
    assert record.getMessage().startswith("8123456 -> needs_llm (")
    assert (record.complaint_id, record.outcome, record.attempt) == ("8123456", "needs_llm", 1)
    assert record.latency_ms >= 0
