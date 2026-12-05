"""Clock port adapters (Section 19). Selected by `ports.clock` in config/adapters.yaml.

The platform's own timers (approval timeouts, telemetry look-back) always use the system clock:
events carry real timestamps. The selection decides "as of when" a replayed window is judged:
`scenario` = at the window's own end; `system` = now, which marks old data as stale.
"""

from __future__ import annotations

from datetime import datetime, timezone

NAMES = ("scenario", "system")


class SystemClock:
    name = "system"

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FixedClock:
    """The moment a replayed window was observed."""

    name = "scenario"

    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def now(self) -> datetime:
        return self.moment


def build(selected: str | None, window_end: datetime) -> SystemClock | FixedClock:
    selected = selected or "scenario"
    if selected not in NAMES:
        raise ValueError(f"unknown clock adapter {selected!r}; use one of {NAMES}")
    return SystemClock() if selected == "system" else FixedClock(window_end)
