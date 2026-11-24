"""Per-client limits on how often the public demo can submit complaints."""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request

from pipeline.config import get_settings

HOUR_SECONDS = 3600

# Past this many clients, ones with no requests left in the window are forgotten
MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    """Allows each client a number of requests in any rolling window, counted in memory.

    Counts are lost on restart and are not shared between API processes, which is
    enough for a single server running the demo.
    """

    def __init__(self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock

        self.hits: dict[str, deque[float]] = defaultdict(deque)
        # Sync endpoints run in a thread pool, so two requests can check at once
        self.lock = threading.Lock()

    def check(self, client: str) -> float | None:
        """Count a request from this client: None if it is allowed, or the seconds to wait if not."""

        now = self.clock()
        window_start = now - self.window_seconds

        with self.lock:
            if len(self.hits) > MAX_TRACKED_CLIENTS:
                self.forget_idle_clients(window_start)

            hits = self.hits[client]
            while hits and hits[0] <= window_start:
                hits.popleft()

            if len(hits) >= self.limit:
                # Allowed again once the oldest counted request leaves the window
                return hits[0] - window_start

            hits.append(now)
            return None

    def forget_idle_clients(self, window_start: float) -> None:
        idle = [client for client, hits in self.hits.items() if not hits or hits[-1] <= window_start]
        for client in idle:
            del self.hits[client]


try_it_limiter = RateLimiter(get_settings().try_it_limit_per_hour, HOUR_SECONDS)


def get_try_it_limiter() -> RateLimiter:
    """Endpoints ask for the limiter through this, so tests can start each with a fresh one."""

    return try_it_limiter


def enforce(limiter: RateLimiter, request: Request, detail: str) -> None:
    """Count this request against the client's limit, and reject it with 429 if it is over."""

    client = request.client.host if request.client else "unknown"

    wait = limiter.check(client)
    if wait is not None:
        raise HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(math.ceil(wait))})


def limit_try_it(request: Request, limiter: RateLimiter = Depends(get_try_it_limiter)) -> None:
    """Reject the request with 429 once this client has used up its hourly submissions."""

    enforce(limiter, request, "Too many complaints submitted, please try again later")
