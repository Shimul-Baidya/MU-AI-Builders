"""R14 Learn: a post-incident review built only from the event stream and the recomputed view.

Pure: no I/O. Every line of the review points back to an event (type, actor, time); nothing is invented
and nothing is rewritten. Times are stored UTC and shown BST (+06:00).
"""

from __future__ import annotations

from core.timeutil import parse_ts, to_bst_iso

SUMMARY = {
    "observations_ingested": lambda p: f"{p.get('requests', 0):,} requests, {p.get('logs', 0)} logs, "
                                       f"{p.get('spans', 0)} spans, {p.get('changes', 0)} changes ingested",
    "injection_flagged": lambda p: f"instruction-like text in {p.get('source')} ({', '.join(p.get('markers', []))}): "
                                   "recorded as evidence, not obeyed",
    "incident_detected": lambda p: p.get("title") or "incident detected",
    "severity_changed": lambda p: f"{p.get('level')}: {p.get('reason', '')}",
    "cause_attributed": lambda p: f"cause {p.get('object')} {p.get('field')} {p.get('old')} -> {p.get('new')}",
    "cause_declined": lambda p: "cause declined: " + "; ".join(p.get("missing_evidence") or [])[:200],
    "plan_proposed": lambda p: "plan: " + ", ".join(p.get("actions") or []),
    "plan_edited": lambda p: f"plan edited by a human ({p.get('rationale') or 'no rationale'}), stored as a correction",
    "correction_recorded": lambda p: f"cause corrected to {p.get('object')} {p.get('field')}",
    "attribution_confirmed": lambda p: "cause confirmed",
    "approval_granted": lambda p: f"{p.get('action_id')} approved ({p.get('rationale') or 'no rationale'})",
    "approval_rejected": lambda p: f"{p.get('action_id')} rejected",
    "action_refused": lambda p: f"{p.get('action_id')} refused: {p.get('error') or p.get('reason')}",
    "action_requested": lambda p: f"{p.get('action_id')} requested",
    "action_executed": lambda p: f"{p.get('action_id')} executed: {p.get('before')} -> {p.get('after')}",
    "action_replayed": lambda p: f"{p.get('action_id')} re-submitted with the same key: no second effect",
    "recovery_verified": lambda p: f"verified: cause removed {p.get('cause_removed')}, "
                                   f"symptom resolved {p.get('symptom_resolved')}",
    "agent_run_started": lambda p: f"agent run ({p.get('adapter')})",
    "agent_run_finished": lambda p: f"agent stopped: {p.get('stopped_reason')} after {p.get('steps')} steps",
    "agent_report": lambda p: f"agent: {p.get('action')} {p.get('result')}",
    "incident_escalated": lambda p: f"escalated: {p.get('reason') or p.get('why') or ''}",
    "incident_resolved": lambda p: "resolved",
}
SKIP = {"agent_step", "reasoning_completed", "attribution_started", "replay_suppressed"}
MILESTONES = (("detected", "incident_detected"), ("attributed", "cause_attributed"),
              ("approved", "approval_granted"), ("executed", "action_executed"),
              ("verified", "recovery_verified"), ("resolved", "incident_resolved"))


def _minutes(a: str | None, b: str | None) -> float | None:
    ta, tb = parse_ts(a), parse_ts(b)
    return round((tb - ta).total_seconds() / 60, 1) if ta and tb else None


def review(view: dict, events: list[dict]) -> dict:
    first = {}
    for e in events:
        first.setdefault(e["type"], e["ts"])
    start = events[0]["ts"] if events else None
    timeline = [{"ts_bst": to_bst_iso(parse_ts(e["ts"]).replace(microsecond=0)), "type": e["type"],
                 "actor": e["actor"], "role": e["role"],
                 "what": SUMMARY[e["type"]](e["payload"]) if e["type"] in SUMMARY else e["type"].replace("_", " ")}
                for e in events if e["type"] not in SKIP]
    chosen = next((c for c in view.get("candidates") or [] if c["id"] == (view.get("attribution") or {})
                   .get("candidate_id")), None)
    steps = [e for e in events if e["type"] == "agent_step"]
    rejected: dict[str, int] = {}
    for e in steps:
        for g in e["payload"].get("guardrails") or []:
            if g.get("decision") not in ("ALLOW",):
                rejected[f"{g.get('layer')}:{g.get('decision')}"] = rejected.get(
                    f"{g.get('layer')}:{g.get('decision')}", 0) + 1
    budget = ((view.get("indicator") or {}).get("budget") or {})
    lessons: list[str] = []
    if "correction_recorded" in first:
        lessons.append("a human corrected the cause: the correction is reused by later decisions on the same "
                       "object and field (R14)")
    if "plan_edited" in first:
        lessons.append("a human edited the plan before approving it: check whether the rule-built argument "
                       "should change")
    if "injection_flagged" in first:
        lessons.append("untrusted text carried instructions: it was flagged and ignored; review who can write "
                       "commit messages and logs that reach on-call")
    if (view.get("verification") or {}).get("symptom_resolved") is False:
        lessons.append("the cause was removed but the symptom stayed: add a load-shedding or retry-budget runbook")
    for u in (view.get("attribution") or {}).get("unknowns") or []:
        lessons.append(f"still unknown: {u}")
    body = {
        "incident_id": view.get("id"), "title": view.get("title"), "status": view.get("status"),
        "severity": (view.get("severity") or {}).get("level"),
        "impact": {"user_visible_rate": ((view.get("indicator") or {}).get("user_visible") or {}).get("rate"),
                   "budget_consumed_pct": budget.get("consumed_pct"), "blast": view.get("blast")},
        "cause": {"state": (view.get("attribution") or {}).get("state"),
                  "object": chosen["object"] if chosen else None, "field": chosen["field"] if chosen else None,
                  "old": chosen["old"] if chosen else None, "new": chosen["new"] if chosen else None,
                  "mechanism": chosen["mechanism"] if chosen else None,
                  "ruled_out": len(view.get("ruled_out") or []),
                  "precedents": (view.get("attribution") or {}).get("precedents") or []},
        "durations_minutes": {name: _minutes(start, first.get(t)) for name, t in MILESTONES},
        "agent": {"steps": len(steps), "guardrail_decisions_not_allowed": rejected,
                  "runs": sum(e["type"] == "agent_run_started" for e in events)},
        "timeline": timeline, "lessons": lessons,
    }
    body["markdown"] = _markdown(body)
    return body


def _pct(x) -> str:
    return f"{x:.2f} %" if isinstance(x, (int, float)) else "unknown"


def _markdown(b: dict) -> str:
    c = b["cause"]
    lines = [f"# Post-incident review: {b['incident_id']}", "", f"**{b['title']}**", "",
             f"- Status: {b['status']} · severity {b['severity']}",
             f"- Budget consumed: {_pct(b['impact']['budget_consumed_pct'])}",
             f"- Cause ({c['state']}): {c['object']} {c['field']} {c['old']} -> {c['new']} ({c['mechanism']})",
             f"- Ruled out: {c['ruled_out']} alternatives",
             f"- Agent: {b['agent']['steps']} steps, guardrail holds and rejections "
             f"{b['agent']['guardrail_decisions_not_allowed']}",
             "", "## Time to each milestone (minutes from ingest)", ""]
    lines += [f"- {k}: {v if v is not None else 'not reached'}" for k, v in b["durations_minutes"].items()]
    lines += ["", "## Timeline (BST)", ""]
    lines += [f"- {t['ts_bst']} · {t['actor']} ({t['role']}) · {t['what']}" for t in b["timeline"]]
    lines += ["", "## Lessons", ""] + [f"- {x}" for x in b["lessons"] or ["none recorded"]]
    return "\n".join(lines) + "\n"
