"""Section 20 human checkpoint: an edited plan is executed with the edit recorded (as a correction).

Scenario A is replayed; the action is picked by content (a held action with a target value).
"""

from __future__ import annotations

import os
import tempfile
import time

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="edit-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402

SRE = {"x-actor": "sre-demo", "x-role": "sre-oncall"}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "edit.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setattr(main.sardar, "schedule", lambda *a, **k: None)
    return TestClient(main.app)


def held_action(api) -> tuple[dict, dict]:
    r = api.post("/api/replays", json={"scenario": "A", "reading": "part1"})
    view = api.get(f"/api/incidents/{r.json()['incident_ids'][0]}").json()
    act = next(a for a in view["plan"]["actions"] if a["state"] == "HELD" and "to" in (a.get("args") or {}))
    return view, act


def edit(api, view, act, args, role="sre-oncall", plan_id=None):
    body = {"action_id": act["id"], "args": args, "actor": "sre-demo", "role": role, "rationale": "keep headroom"}
    return api.post(f"/api/incidents/{view['id']}/plans/{plan_id or view['plan']['id']}/edit", json=body)


def approve(api, view, act, args_hash):
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "decision": "approve", "args_hash": args_hash,
            "actor": "sre-demo", "role": "sre-oncall", "rationale": "reviewed the edit"}
    return api.post(f"/api/incidents/{view['id']}/approvals", json=body)


def test_an_edited_plan_is_executed_with_the_edit_recorded(api):
    view, act = held_action(api)
    old_hash, new_value = act["args_hash"], str(int(act["args"]["to"]) - 20)
    assert approve(api, view, act, old_hash).status_code == 200  # approved before the edit
    r = edit(api, view, act, {"to": new_value})
    assert r.status_code == 200 and r.json()["args"]["to"] == new_value
    after = next(a for a in api.get(f"/api/incidents/{view['id']}").json()["plan"]["actions"] if a["id"] == act["id"])
    assert after["edited"] and after["args"]["to"] == new_value and after["args_hash"] != old_hash
    assert after["state"] == "HELD"  # the old approval no longer counts: the arguments changed

    key = {"plan_id": view["plan"]["id"], "action_id": act["id"], "idempotency_key": "k-edited", "actor": "sre-demo"}
    assert api.post(f"/api/incidents/{view['id']}/actions", json=key, headers=SRE).status_code == 409
    assert approve(api, view, act, old_hash).status_code == 409  # an approval for the old arguments is refused
    assert approve(api, view, act, after["args_hash"]).status_code == 200
    assert api.post(f"/api/incidents/{view['id']}/actions", json={**key, "idempotency_key": "k-edited-2"},
                    headers=SRE).status_code == 202
    main.dispatch_pending("test-worker")  # or the app's own dispatcher thread, if another test started it
    deadline = time.monotonic() + 5
    while "action_executed" not in [e["type"] for e in api.get(f"/api/history/{view['id']}").json()]:
        assert time.monotonic() < deadline, "the action was never applied"
        time.sleep(0.05)
    events = api.get(f"/api/history/{view['id']}").json()
    edited = next(e for e in events if e["type"] == "plan_edited")["payload"]
    assert edited["before"]["to"] == act["args"]["to"] and edited["after"]["to"] == new_value
    assert edited["stored_as"] == "correction" and edited["rationale"] == "keep headroom"
    executed = next(e for e in events if e["type"] == "action_executed")["payload"]
    assert list(executed["intended"].values()) == [new_value]  # what ran is the edited value


@pytest.mark.parametrize("args, role, status, code", [
    ({"nope": "1"}, "sre-oncall", 422, "VALIDATION_ERROR"),       # only the action's own arguments
    ({"to": {"x": 1}}, "sre-oncall", 422, "VALIDATION_ERROR"),    # plain values only
    ({"to": "150"}, "eng-manager", 403, "FORBIDDEN_ROLE"),
])
def test_bad_edits_are_refused(api, args, role, status, code):
    view, act = held_action(api)
    r = edit(api, view, act, args, role=role)
    assert r.status_code == status and r.json()["error"] == code


def test_unknown_plan_or_action_is_404(api):
    view, act = held_action(api)
    assert edit(api, view, act, {"to": "150"}, plan_id="PLAN-NOPE").status_code == 404
    assert edit(api, view, {**act, "id": "ACT-NOPE"}, {"to": "150"}).status_code == 404
