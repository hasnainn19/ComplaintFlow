"""Lets a worker stop cleanly when asked, instead of being cut off partway through a message."""

from __future__ import annotations

import logging
import signal

log = logging.getLogger("shutdown")


class StopRequest:
    """Set when the process is asked to stop: SIGTERM, or SIGINT from Ctrl+C.

    `docker compose stop` and hosting platforms send SIGTERM, then force the process
    to end if it hasn't exited after a grace period (10 seconds in Docker). Workers
    check `requested` between messages, so the message in progress is finished and
    committed before they exit. Asking a second time stops straight away.
    """

    def __init__(self) -> None:
        self.requested = False

        # Signal handlers can only be installed from the main thread, which is where workers run
        signal.signal(signal.SIGINT, self._request)
        signal.signal(signal.SIGTERM, self._request)

    def _request(self, signum: int, frame) -> None:
        if self.requested:
            raise KeyboardInterrupt

        log.info("Stop requested (%s), finishing the current message", signal.Signals(signum).name)
        self.requested = True
