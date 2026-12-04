"""The deterministic Sardar: the tool calls a careful on-call engineer makes, built from the view.

Same output shape as a model's tool proposal, so the same five guardrail layers check it. Used
when no model is configured, and as the reference trajectory in tests.
"""

from __future__ import annotations

import json

SUMMARY = {"query_metrics": "confirm users are hurt and how fast the budget burns",
           "list_changes": "list changes on the object the failure mechanism points at",
           "propose_attribution": "propose the cause that the mechanism, direction and evidence agree on",
           "propose_plan": "propose the rule-built plan; the safety chain decides what may run",
           "ask_operator": "no change is proven to cause this: ask one specific question instead of guessing"}


def _step(tool: str, role: str, evidence: list[str], **args) -> tuple[str, dict]:
    summary = SUMMARY.get(tool, f"propose {tool} under its runbook; a human or the safety chain decides")
    return json.dumps({"tool": tool, "args": args, "evidence": evidence}), {"adapter": "rules", "kind": "tool",
                                                                           "role": role, "summary": summary}


class RulesAgent:
    name = "rules"

    def outputs(self, view: dict) -> list[tuple[str, dict]]:
        att = view.get("attribution") or {}
        cand = next((c for c in view.get("candidates") or [] if c.get("id") == att.get("candidate_id")), None)
        metrics = sorted(k for k in view.get("evidence") or {} if k.startswith("MET-"))[:3]
        steps = [_step("query_metrics", "triage", metrics, service=(view.get("indicator") or {}).get("service"))]
        if cand is None:
            steps.append(_step("ask_operator", "critic", [], question=att.get("question")
                               or "no change is proven to cause this; which source should be searched next?"))
            return steps
        change = (cand.get("change") or {}).get("id")
        cited = [e for e in [change, *(cand.get("evidence") or [])] if e in (view.get("evidence") or {})]
        steps.append(_step("list_changes", "investigator", [change] if change in cited else [],
                           object=cand.get("object")))
        steps.append(_step("propose_attribution", "investigator", cited, candidate=cand.get("id")))
        plan = view.get("plan") or {}
        steps.append(_step("propose_plan", "scribe", [], plan_id=plan.get("id")))
        usable = [a for a in plan.get("actions") or [] if a.get("action") != "escalate" and a.get("state") != "REFUSED"]
        write = next((a for a in usable if a.get("state") == "READY"), usable[0] if usable else None)
        if write:
            steps.append(_step(write["action"], "scribe", cited, target=write.get("target"),
                               to_value=(write.get("args") or {}).get("to"),
                               idempotency_key=f"agent-{view.get('id')}-{write['id']}"))
        return steps
