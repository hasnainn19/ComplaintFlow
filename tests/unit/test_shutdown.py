"""Unit tests for pipeline/shutdown.py."""

from __future__ import annotations

import signal

import pytest

from pipeline.shutdown import StopRequest


@pytest.fixture
def stop():
    """A StopRequest, with pytest's own signal handlers put back afterwards."""

    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}

    yield StopRequest()

    for sig, handler in previous.items():
        signal.signal(sig, handler)


def test_not_requested_until_a_signal_arrives(stop):
    assert stop.requested is False


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
def test_a_signal_requests_a_stop(stop, sig):
    signal.getsignal(sig)(sig, None)

    assert stop.requested is True


def test_a_second_signal_stops_straight_away(stop):
    handler = signal.getsignal(signal.SIGTERM)
    handler(signal.SIGTERM, None)

    with pytest.raises(KeyboardInterrupt):
        handler(signal.SIGTERM, None)
