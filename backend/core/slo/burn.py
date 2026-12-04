"""R1: multi-window multi-burn-rate ladder (Section 5), in both readings of a short fixture.

burn = error rate / (1 - objective). A tier FIRES only when its long AND short windows burn
at or above its factor.

A 5-minute fixture has no real long window, so the reading (config `reading`) states the
assumption:
  part1      Appendix C "if the rate held": a tier whose short window fits in the fixture is
             evaluated with the long window extrapolated from it; wider tiers are
             INSUFFICIENT_DATA.
  corrected  Section 17 item 5: the window is preceded by a clean prior at the same request
             rate. A tier whose short window burns but whose long one has not caught up gets
             projected_fire_at: when it will page if the rate holds.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from core.timeutil import duration_seconds

READINGS = ("part1", "corrected")


@dataclass(frozen=True)
class TierResult:
    tier: int
    long: str
    short: str
    factor: float
    action: str
    burn_long: float | None
    burn_short: float | None
    state: str  # FIRING | PROJECTED (not firing yet, pages at projected_fire_at) | NOT_FIRING | INSUFFICIENT_DATA
    projected_fire_at: datetime | None
    assumption: str


def burn_factor(error_rate: float, objective: float) -> float:
    return error_rate / (1.0 - objective)


def _burn_over(errors: int, total: int, window_s: float, objective: float, span_s: float) -> float:
    if not total:
        return 0.0
    if span_s <= window_s:
        return burn_factor(errors / total, objective)
    return burn_factor(errors / (total * span_s / window_s), objective)  # clean prior


def evaluate(ladder: list[dict], errors: int, total: int, window_start: datetime,
             window_s: float, objective: float, reading: str) -> list[TierResult]:
    if reading not in READINGS:
        raise ValueError(f"reading must be one of {READINGS}, got {reading!r}")
    out = []
    for t in ladder:
        long_s, short_s = duration_seconds(t["long"]), duration_seconds(t["short"])
        factor = float(t["factor"])
        common = dict(tier=int(t["tier"]), long=str(t["long"]), short=str(t["short"]), factor=factor,
                      action=str(t.get("action", "page")))
        if reading == "part1":
            if short_s > window_s:
                out.append(TierResult(**common, burn_long=None, burn_short=None, state="INSUFFICIENT_DATA",
                                      projected_fire_at=None,
                                      assumption=f"short window {t['short']} is longer than the data"))
                continue
            b = _burn_over(errors, total, window_s, objective, short_s)
            out.append(TierResult(**common, burn_long=b, burn_short=b,
                                  state="FIRING" if b >= factor else "NOT_FIRING", projected_fire_at=None,
                                  assumption="long window extrapolated from the short one (Appendix C)"))
            continue
        b_long = _burn_over(errors, total, window_s, objective, long_s)
        b_short = _burn_over(errors, total, window_s, objective, short_s)
        firing = b_long >= factor and b_short >= factor
        projected = None
        if not firing and b_short >= factor and errors:
            needed = factor * (1.0 - objective) * total * long_s / window_s
            projected = window_start + timedelta(seconds=needed / (errors / window_s))
        out.append(TierResult(**common, burn_long=b_long, burn_short=b_short,
                              state="FIRING" if firing else "PROJECTED" if projected else "NOT_FIRING",
                              projected_fire_at=projected,
                              assumption="clean prior at the same request rate (Section 17 item 5)"))
    return out
