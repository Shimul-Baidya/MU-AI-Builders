"""Section 9 lifecycle (State pattern): statuses and the only transitions allowed between them.

Status changes happen only through `transition`, so an invalid move is impossible by
construction: it raises InvalidTransition, which callers record and answer with 409.
"""

from __future__ import annotations

STATUSES = ("DETECTED", "ATTRIBUTING", "ATTRIBUTED", "NEEDS_REVIEW", "PLANNING", "AWAITING_APPROVAL",
            "EXECUTING", "VERIFYING", "RESOLVED", "ESCALATED")

ALLOWED: dict[str, set[str]] = {
    "DETECTED": {"ATTRIBUTING"},
    "ATTRIBUTING": {"ATTRIBUTED", "NEEDS_REVIEW"},
    "ATTRIBUTED": {"PLANNING"},
    "NEEDS_REVIEW": {"ATTRIBUTING"},
    "PLANNING": {"AWAITING_APPROVAL", "EXECUTING", "ESCALATED"},
    "AWAITING_APPROVAL": {"EXECUTING", "NEEDS_REVIEW", "ESCALATED"},  # approval timeout escalates
    "EXECUTING": {"VERIFYING", "ESCALATED"},
    "VERIFYING": {"RESOLVED", "PLANNING", "ESCALATED"},
    "RESOLVED": {"ATTRIBUTING"},  # reopen, preserving the closure
    "ESCALATED": {"PLANNING"},  # a human resumes ownership
}


class InvalidTransition(Exception):
    def __init__(self, current: str, target: str) -> None:
        super().__init__(f"cannot move from {current} to {target}; allowed: {sorted(ALLOWED.get(current, ()))}")
        self.current = current
        self.target = target


def transition(current: str | None, target: str) -> str:
    if target not in STATUSES:
        raise InvalidTransition(str(current), target)
    if current is None:
        if target != "DETECTED":
            raise InvalidTransition("(new)", target)
        return target
    if target not in ALLOWED.get(current, set()):
        raise InvalidTransition(current, target)
    return target


def fold(events: list[dict]) -> str | None:
    """Current status from the event stream (Event Sourcing): the last recorded status."""
    status = None
    for e in events:
        new = (e.get("payload") or {}).get("status")
        if new:
            status = new
    return status
