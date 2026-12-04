"""R6/R12: verification after a remediation, from a simulated post-action window.

There is no real cluster, so recovery is *simulated* from the same observations, and the view
says so. Two facts are recorded separately (Section 9 "processing vs decision", R12):

  cause_removed     the live configuration now holds the value the action intended
  symptom_resolved  the user-visible SLI stays at or above the objective for the whole hold period

The post-action error count is the user-visible error count minus the failures the chosen cause
itself explains: its own counted signal when one exists (for a pool overflow: the UO-flagged
request count at the caller), else every failure when the cause's mode is the only failure mode
in the evidence. Failures with any other origin stay, so a fixture whose steady state is already
above the budget (Part I scenario B) honestly does not "recover".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from core.attribution import FAILURE_MODES
from core.timeutil import to_bst_iso

# chosen mechanism -> the signal mode whose failures disappear when the cause is removed
EXPLAINED_BY = {
    "upstream_overflow": "upstream_overflow",
    "invalid_value_applied": "service_down",
    "pod_crashloop": "pod_crashloop",
}
# mechanisms whose failures are already excluded from the user-visible SLI (removing them changes nothing there)
EXCLUDED_MECHANISMS = {"canary_regression", "rate_limited"}


@dataclass
class Verification:
    cause_removed: bool
    symptom_resolved: bool
    errors_after: int
    total: int
    sli_after: float
    objective: float
    hold_minutes: float
    series: list[dict] = field(default_factory=list)
    reason: str = ""
    simulated: bool = True

    @property
    def recovered(self) -> bool:
        return self.cause_removed and self.symptom_resolved

    def as_dict(self) -> dict:
        return {"cause_removed": self.cause_removed, "symptom_resolved": self.symptom_resolved,
                "recovered": self.recovered, "errors_after": self.errors_after, "total": self.total,
                "sli_after": self.sli_after, "objective": self.objective, "hold_minutes": self.hold_minutes,
                "series": self.series, "reason": self.reason, "simulated": self.simulated}


def explained_errors(mechanism: str, signals: list, user_errors: int, upstream: str | None) -> int:
    """How many user-visible failures the chosen cause accounts for, from its own signal."""
    if mechanism in EXCLUDED_MECHANISMS:
        return 0
    mode = EXPLAINED_BY.get(mechanism)
    mine = [s for s in signals if s.mode == mode and (upstream is None or s.upstream in (None, upstream))]
    counted = [s.value for s in mine if s.kind == "metric" and s.value]
    if counted:
        return min(user_errors, int(max(counted)))
    other_failures = [s for s in signals if s.mode in FAILURE_MODES and s.mode != mode]
    return user_errors if mine and not other_failures else 0


def evaluate(*, mechanism: str, signals: list, upstream: str | None, user_errors: int, total: int,
             objective: float, hold_minutes: float, live_matches_intended: bool, sli_before: float,
             start: datetime) -> Verification:
    removed = explained_errors(mechanism, signals, user_errors, upstream) if live_matches_intended else 0
    errors_after = max(0, user_errors - removed)
    sli_after = 1.0 - errors_after / total if total else 1.0
    resolved = live_matches_intended and sli_after >= objective
    series = [{"ts": to_bst_iso(start), "sli": sli_before, "phase": "before"}]
    series += [{"ts": to_bst_iso(start + timedelta(minutes=i + 1)), "sli": sli_after, "phase": "hold"}
               for i in range(int(max(1, hold_minutes)))]
    if not live_matches_intended:
        reason = "the live configuration does not hold the intended value (the change did not stick)"
    elif resolved:
        reason = (f"SLI {sli_after:.4%} >= objective {objective:.3%} for the {hold_minutes:g}-minute hold "
                  f"(simulated: {removed:,} failures explained by the cause are gone)")
    else:
        reason = (f"symptom persists: SLI {sli_after:.4%} < objective {objective:.3%} after the cause was removed; "
                  f"{errors_after:,} failures have another origin")
    return Verification(live_matches_intended, resolved, errors_after, total, sli_after, objective,
                        hold_minutes, series, reason)
