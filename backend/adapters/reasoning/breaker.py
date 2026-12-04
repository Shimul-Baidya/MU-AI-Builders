"""Circuit breaker around the LLM: closed -> open after N consecutive failures -> half-open after a pause.

While open, no request reaches the provider and the platform answers with the rules adapter,
labelled as a fallback. One trial request is allowed after `reset_after_seconds`; success
closes the breaker, failure opens it again.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, reset_after_seconds: float = 60.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.failure_threshold = failure_threshold
        self.reset_after_seconds = reset_after_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self.failures = 0
        self.opened_at: float | None = None
        self.last_error: str | None = None

    def configure(self, failure_threshold: int, reset_after_seconds: float) -> None:
        self.failure_threshold, self.reset_after_seconds = int(failure_threshold), float(reset_after_seconds)

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "half_open" if self._clock() - self.opened_at >= self.reset_after_seconds else "open"

    def allow(self) -> bool:
        return self.state != "open"

    def success(self) -> None:
        with self._lock:
            self.failures, self.opened_at, self.last_error = 0, None, None

    def failure(self, reason: str) -> None:
        with self._lock:
            self.failures += 1
            self.last_error = reason
            if self.failures >= self.failure_threshold or self.opened_at is not None:
                self.opened_at = self._clock()

    def snapshot(self) -> dict:
        return {"state": self.state, "consecutive_failures": self.failures, "threshold": self.failure_threshold,
                "reset_after_seconds": self.reset_after_seconds, "last_error": self.last_error}
