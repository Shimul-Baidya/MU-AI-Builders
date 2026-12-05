"""R5/R6: operator commands as pure decisions. The app stores what these functions return.

Each handler takes the incident's current state (status, events, plan with the safety chain
applied) and a request, and returns an Outcome: the events to append, an optional outbox
message, and either a result or an error. Refusals are outcomes too: they are recorded as
events, so the history shows every refused attempt with its reason.

Validation order (statement Section 12): field presence and type -> identifier resolution ->
idempotency -> authorisation and approval -> state preconditions. Idempotency is answered by
the app from the store before `execute` is called, so a replay never meets a 409.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core import lifecycle

APPROVER_ROLES = ("sre-oncall", "platform-engineer")
ATTRIBUTION_ROLES = ("service-owner", "sre-oncall", "platform-engineer")
CLOSER_ROLES = ("sre-oncall", "platform-engineer")


@dataclass
class Outcome:
    events: list[tuple[str, dict]] = field(default_factory=list)
    result: dict | None = None
    error: tuple[int, str, str, dict] | None = None  # (http status, code, message, detail)
    outbox: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class IncidentState:
    id: str
    status: str
    events: list[dict]
    plan: Any  # core.ladder.Plan (actions carry the safety chain), or None
    kill_switch: bool = False
    budget_consumed_pct: float | None = None


def _fail(status: int, code: str, message: str, detail: dict | None = None,
          events: list[tuple[str, dict]] | None = None) -> Outcome:
    return Outcome(events=events or [], error=(status, code, message, detail or {}))


def _missing(body: dict, *names: str) -> Outcome | None:
    missing = [n for n in names if body.get(n) in (None, "")]
    if missing:
        return _fail(422, "VALIDATION_ERROR", f"missing field(s): {', '.join(missing)}", {"fields": missing})
    return None


def find_action(state: IncidentState, plan_id: str, action_id: str):
    plan = state.plan
    if plan is None or plan.id != plan_id:
        return None, _fail(404, "UNKNOWN_REFERENCE", f"plan {plan_id} does not exist on {state.id}",
                           {"plan_id": plan_id})
    action = next((a for a in plan.actions if a.id == action_id), None)
    if action is None:
        return None, _fail(404, "UNKNOWN_REFERENCE", f"action {action_id} is not in plan {plan_id}",
                           {"action_id": action_id, "actions": [a.id for a in plan.actions]})
    return action, None


def _move(current: str, target: str) -> str:
    return lifecycle.transition(current, target)


def can_move(current: str, target: str) -> bool:
    return target in lifecycle.ALLOWED.get(current, set())


def _invalid(state: IncidentState, target: str, what: str) -> Outcome:
    return _fail(409, "INVALID_TRANSITION", f"cannot {what} while the incident is {state.status}",
                 {"current_status": state.status, "wanted": target,
                  "allowed": sorted(lifecycle.ALLOWED.get(state.status, set()))})


# ---- attribution review (decision state, separate from what the pipeline claimed) ------------
def attribution(state: IncidentState, body: dict, actor: str, role: str, known_objects: set[str]) -> Outcome:
    if bad := _missing(body, "decision"):
        return bad
    decision = body["decision"]
    if decision not in ("confirm", "correct", "decline"):
        return _fail(422, "VALIDATION_ERROR", "decision must be confirm, correct or decline", {"decision": decision})
    if role not in ATTRIBUTION_ROLES:
        return _fail(403, "FORBIDDEN_ROLE", f"role {role!r} cannot review an attribution",
                     {"allowed_roles": list(ATTRIBUTION_ROLES)})
    base = {"decision": decision, "actor": actor, "role": role, "rationale": body.get("rationale"),
            "ruled_out": list(body.get("ruled_out") or [])}
    if decision == "correct":
        if bad := _missing(body, "object_kind", "object_name", "field"):
            return bad
        obj = f"{body['object_kind']}/{body['object_name']}"
        if obj not in known_objects:
            return _fail(404, "UNKNOWN_REFERENCE", f"{obj} is not an object in this incident's observations",
                         {"object": obj, "known": sorted(known_objects)})
        correction = {**base, "object": obj, "field": body["field"], "previous_value": body.get("previous_value"),
                      "current_value": body.get("current_value"), "change_event": body.get("change_event")}
        events = [("correction_recorded", correction)]
        if state.status == "NEEDS_REVIEW":  # a reviewer supplied the cause: back through ATTRIBUTING
            events.append(("attribution_started", {"by": actor, "status": _move("NEEDS_REVIEW", "ATTRIBUTING")}))
            events.append(("cause_attributed", {"object": obj, "field": body["field"], "attributed_by": "human",
                                                "actor": actor, "status": _move("ATTRIBUTING", "ATTRIBUTED")}))
        return Outcome(events, {"recorded": "correction", "object": obj})
    if decision == "confirm":
        if state.plan is None and state.status == "NEEDS_REVIEW":
            return _fail(409, "NOTHING_TO_CONFIRM", "the platform named no cause; correct it instead",
                         {"current_status": state.status})
        events = [("attribution_confirmed", base)]
        if state.status == "NEEDS_REVIEW":  # e.g. held for review after the AI disagreed: back into the chain
            events += _replan(state, actor)
        return Outcome(events, {"recorded": "confirmation",
                                "status": next((p["status"] for _, p in reversed(events) if p.get("status")),
                                               state.status)})
    events = [("attribution_declined", base)]
    if can_move(state.status, "NEEDS_REVIEW"):
        events.append(("review_requested", {"by": actor, "status": _move(state.status, "NEEDS_REVIEW")}))
    return Outcome(events, {"recorded": "decline"})


def _replan(state: IncidentState, actor: str) -> list[tuple[str, dict]]:
    """A human confirmed the rules' cause from NEEDS_REVIEW: walk the same path the pipeline walks."""
    plan = state.plan
    events = [("attribution_started", {"by": actor, "status": _move("NEEDS_REVIEW", "ATTRIBUTING")}),
              ("cause_attributed", {"attributed_by": "rules, confirmed by a human", "actor": actor,
                                    "status": _move("ATTRIBUTING", "ATTRIBUTED")}),
              ("plan_proposed", {"plan_id": plan.id, "actions": [a.action for a in plan.actions],
                                 "status": _move("ATTRIBUTED", "PLANNING")})]
    first = plan.actions[0]
    if first.state == "REFUSED" or first.action == "escalate":
        events.append(("incident_escalated", {"reason": "the plan's first step is a refusal or a hand-over",
                                              "status": _move("PLANNING", "ESCALATED")}))
    elif any(a.state == "HELD" for a in plan.actions):
        events.append(("approval_requested", {"actions": [a.id for a in plan.actions if a.state == "HELD"],
                                              "status": _move("PLANNING", "AWAITING_APPROVAL")}))
    return events


# ---- approvals --------------------------------------------------------------------------------
def approve(state: IncidentState, body: dict, actor: str, role: str, args_hash_of) -> Outcome:
    if bad := _missing(body, "plan_id", "action_id", "decision"):
        return bad
    action, bad = find_action(state, body["plan_id"], body["action_id"])
    if bad:
        return bad
    decision = body["decision"]
    if decision not in ("approve", "reject", "escalate"):
        return _fail(422, "VALIDATION_ERROR", "decision must be approve, reject or escalate", {"decision": decision})
    if role not in APPROVER_ROLES:  # the approval this action waits for is still missing
        return _fail(409, "APPROVAL_REQUIRED", f"role {role!r} cannot approve {action.action}; it needs "
                     f"{' or '.join(APPROVER_ROLES)}", {"approver_roles": list(APPROVER_ROLES), "action_id": action.id})
    expected = args_hash_of(action.args)
    base = {"plan_id": body["plan_id"], "action_id": action.id, "action": action.action, "target": action.target,
            "args_hash": expected, "actor": actor, "role": role, "rationale": body.get("rationale")}
    if decision == "approve":
        last = next((e for e in reversed(state.events) if e["type"] in ("approval_granted", "approval_rejected")
                     and e["payload"].get("action_id") == action.id), None)
        if last and last["type"] == "approval_rejected" and last["payload"].get("args_hash") == expected:
            p = last["payload"]
            return _fail(409, "ACTION_REJECTED", f"{action.action} was rejected by {p.get('actor')} "
                         f"({p.get('role')}); edit the plan to propose it again",
                         {"action_id": action.id, "rejected_by": p.get("actor"), "rationale": p.get("rationale")})
        if body.get("args_hash") and body["args_hash"] != expected:
            return _fail(409, "APPROVAL_REQUIRED", "approval does not match the current action arguments; review again",
                         {"expected_args_hash": expected, "got": body["args_hash"], "args": action.args})
        if action.state == "REFUSED":
            g = next(g for g in action.safety if g.result == "REFUSE")
            return _fail(409, "SELF_HEAL_CONFLICT" if g.guard == "SelfHealOwnershipGuard" else "ACTION_REFUSED",
                         f"{g.guard} refuses this action; an approval cannot override a refusal",
                         {"guard": g.guard, "reason": g.reason},
                         [("action_refused", {**base, "guard": g.guard, "reason": g.reason,
                                              "attempt": "approval"})])
        return Outcome([("approval_granted", base)], {"approved": action.id, "args_hash": expected})
    if decision == "reject":
        events = [("approval_rejected", base)]
        decided = {e["payload"].get("action_id") for e in state.events
                   if e["type"] in ("approval_granted", "approval_rejected", "action_requested", "action_executed")}
        pending = [a.id for a in (state.plan.actions if state.plan else [])
                   if a.id != action.id and a.id not in decided and a.action != "escalate" and a.state != "REFUSED"]
        if not pending and can_move(state.status, "NEEDS_REVIEW"):
            events.append(("review_requested", {"by": actor, "status": _move(state.status, "NEEDS_REVIEW")}))
        return Outcome(events, {"rejected": action.id, "still_to_decide": pending})
    if not can_move(state.status, "ESCALATED"):
        return _invalid(state, "ESCALATED", "escalate")
    return Outcome([("incident_escalated", {**base, "reason": body.get("rationale") or "escalated by a human",
                                            "status": _move(state.status, "ESCALATED")})], {"escalated": True})


# ---- plan edit (a human checkpoint, stored as a correction) --------------------------------------
def edit_plan(state: IncidentState, plan_id: str, body: dict, actor: str, role: str, args_hash_of) -> Outcome:
    """Section 20: approve, EDIT or reject a plan before execution; the edit is stored as a correction.
    Only the action's own arguments may change; the guards re-judge the edited action, and an approval of
    the old arguments stops counting because the args hash changes."""
    if bad := _missing(body, "action_id", "args", "rationale"):
        return bad
    if not isinstance(body["args"], dict) or not body["args"]:
        return _fail(422, "VALIDATION_ERROR", "args must be an object with the arguments to change", {"field": "args"})
    action, bad = find_action(state, plan_id, body["action_id"])
    if bad:
        return bad
    if role not in APPROVER_ROLES:
        return _fail(403, "FORBIDDEN_ROLE", f"role {role!r} cannot edit a plan",
                     {"allowed_roles": list(APPROVER_ROLES)})
    unknown = sorted(set(body["args"]) - set(action.args))
    if unknown:
        return _fail(422, "VALIDATION_ERROR", "only the action's own arguments can be edited",
                     {"unknown": unknown, "editable": sorted(action.args)})
    if any(not isinstance(v, (str, int, float, bool)) for v in body["args"].values()):
        return _fail(422, "VALIDATION_ERROR", "argument values must be plain values", {"field": "args"})
    if any(e["type"] in ("action_requested", "action_executed") and e["payload"].get("action_id") == action.id
           for e in state.events):
        return _fail(409, "INVALID_TRANSITION", f"{action.id} is already executing or executed; it cannot be edited",
                     {"current_status": state.status, "action_id": action.id})
    if state.status in ("RESOLVED", "EXECUTING", "VERIFYING"):
        return _invalid(state, state.status, "edit the plan")
    after = {**action.args, **{k: (str(v) if isinstance(action.args.get(k), str) else v)
                               for k, v in body["args"].items()}}
    if after == action.args:
        return _fail(422, "VALIDATION_ERROR", "the edit changes nothing", {"args": action.args})
    edit = {"plan_id": plan_id, "action_id": action.id, "action": action.action, "target": action.target,
            "before": action.args, "after": after, "args_hash_before": args_hash_of(action.args),
            "args_hash_after": args_hash_of(after), "actor": actor, "role": role, "rationale": body["rationale"],
            "stored_as": "correction"}
    return Outcome([("plan_edited", edit)],
                   {"edited": action.id, "args": after, "args_hash": edit["args_hash_after"],
                    "note": "approve the edited action: an approval of the old arguments no longer counts"})


# ---- execute ------------------------------------------------------------------------------------
def execute(state: IncidentState, body: dict, actor: str, role: str) -> Outcome:
    """Everything after the idempotency check: kill switch, safety chain, state precondition."""
    if bad := _missing(body, "plan_id", "action_id", "idempotency_key"):
        return bad
    action, bad = find_action(state, body["plan_id"], body["action_id"])
    if bad:
        return bad
    base = {"plan_id": body["plan_id"], "action_id": action.id, "action": action.action, "target": action.target,
            "idempotency_key": body["idempotency_key"], "actor": actor, "role": role}
    kept = f"the incident stays {state.status}"
    if state.kill_switch:
        return _fail(409, "KILL_SWITCH_ON", "the kill switch is on: nothing executes", {"current_status": state.status},
                     [("action_refused", {**base, "guard": "kill_switch", "reason": "kill switch on"})])
    if action.state == "REFUSED":
        g = next(g for g in action.safety if g.result == "REFUSE")
        code = "SELF_HEAL_CONFLICT" if g.guard == "SelfHealOwnershipGuard" else "ACTION_REFUSED"
        return _fail(409, code, f"refused by {g.guard}: {g.reason}",
                     {"guard": g.guard, "reason": g.reason, "current_status": state.status, "left_in": kept},
                     [("action_refused", {**base, "guard": g.guard, "reason": g.reason})])
    if action.state == "HELD":
        holds = [g for g in action.safety if g.result == "HOLD" and g.guard != "ApprovalGuard"]
        human = next((g for g in holds if g.guard == "HumanRecencyGuard"), None)
        events = [("action_refused", {**base, "guard": (human or holds[0]).guard if holds else "ApprovalGuard",
                                      "reason": "; ".join(g.reason for g in holds) or "approval missing"})]
        if human:
            ch = action.change
            return _fail(409, "RECENT_HUMAN_CHANGE", human.reason,
                         {"principal": (ch.author or "").split("@", 1)[0] if ch else None,
                          "changed_at": ch.committed_at.isoformat() if ch and ch.committed_at else None,
                          "commit": ch.commit_sha if ch else None, "current_status": state.status,
                          "left_in": kept, "offer": "approve the action after review, or decline the attribution"},
                         events)
        roles = sorted({g.approver_role for g in holds if g.approver_role}) or ["sre-oncall"]
        return _fail(409, "APPROVAL_REQUIRED", f"{action.action} needs approval by {' or '.join(roles)}",
                     {"approver_roles": roles, "holds": [{"guard": g.guard, "reason": g.reason} for g in holds],
                      "current_status": state.status, "left_in": kept}, events)
    if action.action == "escalate":
        if not can_move(state.status, "ESCALATED"):
            return _invalid(state, "ESCALATED", "escalate")
        return Outcome([("incident_escalated", {**base, "reason": "escalation action",
                                                "status": _move(state.status, "ESCALATED")})],
                       {"state": "ESCALATED", **base})
    if not can_move(state.status, "EXECUTING"):
        return _invalid(state, "EXECUTING", f"execute {action.action}")
    approval = next((e for e in reversed(state.events) if e["type"] == "approval_granted"
                     and e["payload"].get("action_id") == action.id), None)
    result = {**base, "state": "EXECUTING", "args": action.args, "channel": action.channel,
              "approval": {"actor": approval["payload"].get("actor"), "role": approval["payload"].get("role"),
                           "rationale": approval["payload"].get("rationale"), "ts": approval.get("ts"),
                           "args_hash": approval["payload"].get("args_hash")} if approval else None}
    return Outcome([("action_requested", {**result, "status": _move(state.status, "EXECUTING")})], result,
                   outbox=[{"topic": "remediation", "incident_id": state.id, **result}])


def replayed(state: IncidentState, key: str, original: dict, actor: str) -> Outcome:
    return Outcome([("action_replayed", {"idempotency_key": key, "actor": actor, "original": original,
                                         "note": "duplicate submission suppressed; no second effect"})],
                   {"replayed": True, "original": original, "idempotency_key": key})


# ---- verification and closure --------------------------------------------------------------
def verification_outcome(state: IncidentState, ver: dict, actor: str, max_attempts: int) -> Outcome:
    if state.status != "VERIFYING":
        return _invalid(state, "VERIFYING", "verify")
    if ver["recovered"]:
        return Outcome([("recovery_verified", {**ver, "actor": actor})], {"recovered": True, **ver})
    failures = 1 + sum(1 for e in state.events if e["type"] == "verification_failed")
    if failures > max_attempts:
        return Outcome([("verification_failed", {**ver, "actor": actor}),
                        ("incident_escalated", {"reason": f"remediation failed {failures} times "
                                                          f"(max_remediation_attempts={max_attempts}); a human owns "
                                                          "this now", "status": _move("VERIFYING", "ESCALATED")})],
                       {"recovered": False, "escalated": True, **ver})
    return Outcome([("verification_failed", {**ver, "actor": actor, "status": _move("VERIFYING", "PLANNING")})],
                   {"recovered": False, **ver})


def close(state: IncidentState, body: dict, actor: str, role: str) -> Outcome:
    if role not in CLOSER_ROLES:
        return _fail(403, "FORBIDDEN_ROLE", f"role {role!r} cannot close incidents",
                     {"allowed_roles": list(CLOSER_ROLES)})
    verified = [e for e in state.events if e["type"] == "recovery_verified"]
    last_attempt = max((e["seq"] for e in state.events if e["type"] == "action_requested"), default=0)
    if not verified or verified[-1]["seq"] < last_attempt:
        return _fail(409, "VERIFICATION_REQUIRED", "a recorded verification is required before closure",
                     {"current_status": state.status},
                     [("closure_refused", {"actor": actor, "role": role, "reason": "no recorded verification",
                                           "current_status": state.status})])
    if not can_move(state.status, "RESOLVED"):
        return _invalid(state, "RESOLVED", "close")
    rec = verified[-1]["payload"]
    payload = {"actor": actor, "role": role, "rationale": body.get("rationale"),
               "budget_consumed_pct": state.budget_consumed_pct,
               "recovery": {k: rec.get(k) for k in ("cause_removed", "symptom_resolved", "sli_after", "objective")},
               "status": _move(state.status, "RESOLVED")}
    return Outcome([("incident_resolved", payload)], {"resolved": True, **payload})


def resume(state: IncidentState, actor: str, role: str, rationale: str | None) -> Outcome:
    if role not in APPROVER_ROLES:
        return _fail(403, "FORBIDDEN_ROLE", f"role {role!r} cannot take ownership",
                     {"allowed_roles": list(APPROVER_ROLES)})
    if not can_move(state.status, "PLANNING") or state.status != "ESCALATED":
        return _invalid(state, "PLANNING", "resume")
    reason = next((e["payload"].get("reason") for e in reversed(state.events) if e["type"] == "incident_escalated"),
                  None)
    return Outcome([("incident_resumed", {"actor": actor, "role": role, "rationale": rationale,
                                          "escalation_reason": reason, "status": _move("ESCALATED", "PLANNING")})],
                   {"status": "PLANNING"})
