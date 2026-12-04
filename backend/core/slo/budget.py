"""R1: error budget. allowed = (1 - objective) x requests in the budget window (Appendix C)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    allowed_failures: float
    consumed_failures: int
    window_days: float

    @property
    def consumed_pct(self) -> float:
        return 100.0 * self.consumed_failures / self.allowed_failures if self.allowed_failures else 100.0

    @property
    def remaining_pct(self) -> float:
        return 100.0 - self.consumed_pct


def compute(objective: float, requests_per_second: float, window_days: float,
            user_visible_failures: int) -> Budget:
    if not 0 < objective < 1:
        raise ValueError(f"objective must be between 0 and 1, got {objective}")
    allowed = (1.0 - objective) * requests_per_second * window_days * 86400
    return Budget(allowed, user_visible_failures, window_days)
