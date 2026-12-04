"""Agentic checks (statement §20, R15): autonomy levels and the kill switch, through the HTTP API.

The judges' list (cases-part2.json agentic_checks): a trajectory replayed step by step; the same
action held at L2 and executed at L3 after the operator changes the level; an edited plan executed
with the edit recorded; the kill switch stopping a running agent. The parts that exist today are
checked here; the rest skip until their endpoints land. Every check puts the level and the kill
switch back as it found them.
"""

from __future__ import annotations

import pytest

from . import oracle
from .driver import NotReady, need
from .paths import cases, fixture_file, not_ready

CASES = cases(1)
LEVELS = ("L0", "L1", "L2", "L3")


def call(fn, *args):
    try:
        return fn(*args)
    except NotReady as exc:
        not_ready(str(exc))


def req(platform, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    return call(platform.request, method, path, body)


@pytest.fixture
def agent_state(platform):
    """The agent's level and kill switch before the check; restored afterwards."""
    st, cfg = req(platform, "GET", "/config/agent")
    assert st == 200, (st, cfg)
    autonomy = cfg.get("autonomy") or {}
    before = {"level": autonomy.get("default", "L1"), "kill": bool(autonomy.get("kill_switch"))}
    yield before
    platform.request("POST", "/kill-switch", {"on": before["kill"]})
    platform.request("POST", "/autonomy", {"level": before["level"]})


def view_for(replays, select) -> dict:
    for c in CASES:
        path = fixture_file(c["fixture"])
        if path.exists() and select(c, oracle.load_cached(str(path))):
            view = replays.view(c, "part1")
            assert view is not None
            return view
    pytest.skip("no Part I case matches this check's content")


def not_pass(action: dict) -> set[str]:
    return {str(g.get("guard")) for g in action.get("safety") or [] if str(g.get("result")).upper() != "PASS"}


def reversible(action: dict) -> bool:
    r = action.get("reversible")
    return bool(r.get("value")) if isinstance(r, dict) else bool(r)


def canary_action(platform, view: dict) -> dict:
    """The idempotent, reversible action on a bot-authored canary change (B), re-read live."""
    fresh = platform.incident(view["id"])
    acts = [a for a in need(fresh, "plan", "actions")
            if str(a.get("idempotency", "")).lower() == "idempotent" and reversible(a)]
    if not acts:
        pytest.skip("no idempotent, reversible action in this plan")
    return acts[0]


def test_kill_switch_drops_every_incident_to_L0(platform, replays, agent_state):
    view = view_for(replays, lambda c, d: bool(oracle.active_canary_routes(d)))
    st, body = req(platform, "POST", "/kill-switch", {"on": True})
    assert st == 200, (st, body)
    after = platform.incident(view["id"])
    agent = need(after, "agent")
    assert agent.get("kill_switch") is True and agent.get("autonomy") == "L0", agent
    ready = [a["action"] for a in need(after, "plan", "actions") if str(a.get("state")).upper() == "READY"]
    assert not ready, f"with the kill switch on nothing may be ready to run: {ready}"
    st, body = req(platform, "POST", "/kill-switch", {"on": False})
    assert st == 200 and need(platform.incident(view["id"]), "agent").get("kill_switch") is False


def test_level_change_is_validated_and_recorded(platform, replays, agent_state):
    view = view_for(replays, lambda c, d: bool(oracle.active_canary_routes(d)))
    st, body = req(platform, "POST", "/autonomy", {"level": "L9"})
    assert st == 422 and body.get("error") == "VALIDATION_ERROR", (st, body)
    target = "L2" if agent_state["level"] != "L2" else "L3"
    st, body = req(platform, "POST", "/autonomy", {"level": target})
    assert st == 200, (st, body)
    assert need(platform.incident(view["id"]), "agent").get("autonomy") == target
    events = call(platform.get, f"/history/{view['id']}")
    events = events.get("events") if isinstance(events, dict) else events
    changed = [e for e in events or [] if e.get("type") == "autonomy_changed"]
    assert changed, "the level change is recorded in the history"
    assert changed[-1].get("actor"), "with who made it"


@pytest.mark.xfail(reason="#51: at L2 an L2 action is READY without approval", strict=False)
def test_same_action_held_at_L2_and_ready_at_L3(platform, replays, agent_state):
    """§20 judges' check: the same idempotent action is held at L2 (needs approval) and runs at L3."""
    view = view_for(replays, lambda c, d: bool(oracle.active_canary_routes(d)))
    req(platform, "POST", "/kill-switch", {"on": False})
    req(platform, "POST", "/autonomy", {"level": "L2"})
    at_l2 = canary_action(platform, view)
    assert str(at_l2.get("state")).upper() == "HELD", f"L2: {at_l2.get('state')}"
    assert "ApprovalGuard" in not_pass(at_l2), "L2 means act with approval"
    req(platform, "POST", "/autonomy", {"level": "L3"})
    at_l3 = canary_action(platform, view)
    assert at_l3.get("id") == at_l2.get("id"), "the same action"
    assert not not_pass(at_l3), f"L3: idempotent, reversible, allowlisted -> no hold, got {not_pass(at_l3)}"


def test_kill_switch_refuses_execution(platform, replays, agent_state):
    """Plan §4.5: with the kill switch on, execution answers 409 KILL_SWITCH_ON."""
    view = view_for(replays, lambda c, d: bool(oracle.active_canary_routes(d)))
    action = canary_action(platform, view)
    req(platform, "POST", "/kill-switch", {"on": True})
    body = {"plan_id": need(view, "plan", "id"), "action_id": action["id"],
            "idempotency_key": "acceptance-kill-switch", "actor": "acceptance-sre"}
    st, got = req(platform, "POST", f"/incidents/{view['id']}/actions", body)
    assert st == 409 and got.get("error") == "KILL_SWITCH_ON", (st, got)
