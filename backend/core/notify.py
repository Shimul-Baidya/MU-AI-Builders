"""Which recorded events a human should hear about. A projection: nothing new is stored."""

from __future__ import annotations

HEADLINES = {
    "incident_detected": "incident detected",
    "approval_requested": "approval needed",
    "incident_escalated": "incident escalated",
    "action_executed": "action executed",
    "action_refused": "action refused",
    "recovery_verified": "recovery verified",
    "verification_failed": "verification failed",
    "agent_takeover": "a human took over from the agent",
}


def notices(events: list[dict]) -> list[dict]:
    """Newest first. The text is a fixed headline; free text from telemetry or commits never becomes one."""
    return [{"seq": e["seq"], "incident_id": e["stream_id"], "type": e["type"], "headline": HEADLINES[e["type"]],
             "actor": e["actor"], "ts": e["ts"]}
            for e in sorted(events, key=lambda e: e["seq"], reverse=True) if e["type"] in HEADLINES]
