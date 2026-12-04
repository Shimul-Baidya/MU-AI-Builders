"""R4: an ordered recovery plan from the ladder, least to most invasive, with classifications.

Ladder: 1 retry with backoff, 2 refresh, 3 circuit-break, 4 fall back, 5 roll back,
6 quarantine, 7 escalate to a human. Every action carries idempotency, reversibility and
blast radius. "Restart the service that looks broken" is never a first step: it is listed as
rejected, with the reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.attribution import Attribution, Candidate
from core.safety import Action

LEVEL = {"retry_with_backoff": 1, "refresh": 2, "circuit_break": 3, "fall_back": 4, "roll_back": 5,
         "quarantine": 6, "escalate": 7}


@dataclass
class Plan:
    id: str
    actions: list[Action]
    rejected: list[dict] = field(default_factory=list)


def _revert_args(chosen: Candidate, co: list[Candidate]) -> dict:
    args = {"field": chosen.field, "to": chosen.old, "from": chosen.new}
    if co:
        args["also"] = {c.field: c.old for c in co}
    if chosen.change and chosen.change.commit_sha:
        args["revert_of"] = chosen.change.commit_sha
    return args


def build(attribution: Attribution, per_action: dict, plan_id: str = "PLAN-1") -> Plan | None:
    chosen = attribution.chosen
    if not chosen:
        return None
    co = [c for c in attribution.candidates if c.verdict == "co-changed"]
    actions: list[Action] = []
    rejected: list[dict] = []

    def level_for(name: str, default: str = "L1") -> str:
        return str(per_action.get(name, default))

    def add(**kw) -> None:
        kw.setdefault("autonomy_required", level_for(kw["action"]))
        actions.append(Action(id=f"ACT-{len(actions) + 1}", **kw))

    m = chosen.mechanism
    if m in ("upstream_overflow", "rate_limited", "retry_amplification"):
        args = _revert_args(chosen, co)
        sha = chosen.change.commit_sha if chosen.change else None
        undo = f"re-apply {chosen.new}" + (f" ({sha})" if sha else "")
        add(ladder_level=LEVEL["roll_back"], action="roll_back", target=chosen.object, args=args,
            idempotency="idempotent", reversible={"value": True, "undo": undo},
            blast_radius=f"{chosen.object} only", channel="out_of_band", change=chosen.change)
        add(ladder_level=LEVEL["roll_back"], action="open_revert_pr", target=chosen.object, args=args,
            idempotency="idempotent", reversible={"value": True, "undo": "close the PR, or revert the revert"},
            blast_radius=f"{chosen.object} only", channel="git", change=chosen.change)
        if m != "retry_amplification":
            rejected.append({"action": "restart or scale the service returning the errors",
                             "why": "it is the victim: the configured limit refuses its requests, so restarting "
                                    "adds load and changes nothing"})
    elif m in ("upstream_change", "operator_precedent"):
        if chosen.old is not None:
            add(ladder_level=LEVEL["roll_back"], action="roll_back", target=chosen.object,
                args=_revert_args(chosen, co), idempotency="idempotent",
                reversible={"value": True, "undo": f"set {chosen.field} back to {chosen.new}"},
                blast_radius=f"{chosen.object} only", channel="out_of_band", change=chosen.change)
        add(ladder_level=LEVEL["escalate"], action="escalate", target=chosen.object,
            args={"evidence": chosen.evidence}, idempotency="idempotent",
            reversible={"value": True, "undo": "none needed"}, blast_radius="none (hand-over to a human)",
            channel="none", change=None, autonomy_required="L0")
        if m == "upstream_change":
            rejected.append({"action": "roll back the mesh config (DestinationRule pool limits)",
                             "why": "the upstream answers 503 itself (seen at both reporters, no Envoy flag): "
                                    "the mesh is not refusing anything"})
    elif m == "metastable":
        upstream = chosen.object.partition("/")[2] or chosen.object
        add(ladder_level=LEVEL["circuit_break"], action="shed_load", target=f"Service/{upstream}",
            args={"shed": "client retries to the upstream first, then non-critical routes",
                  "until": "the symptom is resolved over the hold period"},
            idempotency="idempotent", reversible={"value": True, "undo": "remove the shedding rule"},
            blast_radius="shed requests only (bounded, reversible)", channel="out_of_band", change=None)
        add(ladder_level=LEVEL["escalate"], action="escalate", target=f"Service/{upstream}",
            args={"evidence": chosen.evidence}, idempotency="idempotent",
            reversible={"value": True, "undo": "none needed"}, blast_radius="none (hand-over to a human)",
            channel="none", change=None, autonomy_required="L0")
        rejected.append({"action": f"revert {chosen.object} again or roll back the revert",
                         "why": f"the revert is already synced; rolling back would restore {chosen.new}, the bad "
                                "value, and looping reverts never ends a retry storm"})
    elif m == "canary_regression":
        add(ladder_level=LEVEL["fall_back"], action="abort_canary", target=chosen.object,
            args={"canary_weight_percent": 0}, idempotency="idempotent",
            reversible={"value": True, "undo": "restore the canary weight"}, blast_radius="canary subset only",
            channel="out_of_band", change=chosen.change)
        rejected.append({"action": "roll back the stable service", "why": "the stable subset is healthy"})
    elif m == "pod_crashloop":
        add(ladder_level=LEVEL["quarantine"], action="quarantine", target=chosen.object,
            args={"remove_from_endpoints": True}, idempotency="non-idempotent",
            reversible={"value": True, "undo": "restore the pod's readiness label"},
            blast_radius="one replica", channel="out_of_band", change=None)
        rejected.append({"action": "rollout restart of the whole deployment",
                         "why": "the blast radius is one replica; the other replicas are healthy"})
    elif m == "invalid_value_applied":
        add(ladder_level=LEVEL["escalate"], action="escalate", target=chosen.object,
            args={"evidence": chosen.evidence}, idempotency="idempotent",
            reversible={"value": True, "undo": "none needed"}, blast_radius="none (hand-over to a human)",
            channel="none", change=None, autonomy_required="L0")
        rejected.append({"action": f"roll back {chosen.object} again",
                         "why": f"the previous rollback applied {chosen.new}, which crashed the service; "
                                "repeating it would loop"})
    if not actions:
        return None
    return Plan(plan_id, actions, rejected)
