"""R4-R6 through the HTTP API: approve -> execute (idempotent) -> verify -> close, and every refusal.

Scenario letters only pick the organisers' situations; every expectation is about behaviour
(statuses, error codes, event counts), never about a record id.
"""

from __future__ import annotations

import os
import tempfile
import threading
import time

# pytest imports every test module before running any: point the app at a throwaway database
# first (as the acceptance driver does), so importing it here never opens the demo data/ops.db.
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="cmd-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402

SRE = {"x-actor": "sre-demo", "x-role": "sre-oncall"}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "cmd.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    return TestClient(main.app)  # no lifespan: the test drives the dispatcher itself


def inject(api, scenario: str, reading: str = "part1") -> dict:
    r = api.post("/api/replays", json={"scenario": scenario, "reading": reading})
    assert r.status_code in (200, 201), r.text
    return api.get(f"/api/incidents/{r.json()['incident_ids'][0]}").json()


def action(view: dict, name: str) -> dict:
    return next(a for a in view["plan"]["actions"] if a["action"] == name)


def execute(api, view: dict, act: dict, key: str | None = None):
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "idempotency_key": key or f"k-{act['id']}",
            "actor": "sre-demo"}
    return api.post(f"/api/incidents/{view['id']}/actions", json=body, headers=SRE)


def approve(api, view: dict, act: dict, role: str = "sre-oncall"):
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "decision": "approve",
            "args_hash": act["args_hash"], "actor": "sre-demo", "role": role, "rationale": "reviewed"}
    return api.post(f"/api/incidents/{view['id']}/approvals", json=body)


def drain() -> None:
    """Dispatch the outbox here, or wait for the app's own dispatcher thread if a test started it."""
    main.dispatch_pending()
    deadline = time.monotonic() + 5
    while main.store.outbox_pending() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert main.store.outbox_pending() == 0


def types(api, iid: str) -> list[str]:
    return [e["type"] for e in api.get(f"/api/history/{iid}").json()]


def test_full_chain_with_replay_and_budget(api):
    v = inject(api, "A")
    rb = action(v, "roll_back")
    r = execute(api, v, rb)
    assert r.status_code == 409 and r.json()["error"] == "RECENT_HUMAN_CHANGE"
    assert r.json()["detail"]["principal"] and r.json()["detail"]["current_status"] == "AWAITING_APPROVAL"
    assert approve(api, v, rb).status_code == 200
    assert execute(api, v, rb, "key-1").status_code == 202
    drain()
    v2 = api.get(f"/api/incidents/{v['id']}").json()
    assert v2["status"] == "VERIFYING" and action(v2, "roll_back")["state"] == "EXECUTED"
    again = execute(api, v, rb, "key-1")  # the same submission again: replayed, no second effect
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert main.store.outbox_pending() == 0  # the replay queued nothing
    closed_early = api.post(f"/api/incidents/{v['id']}/closure", json={"rationale": "x"}, headers=SRE)
    assert closed_early.status_code == 409 and closed_early.json()["error"] == "VERIFICATION_REQUIRED"
    ver = api.post(f"/api/incidents/{v['id']}/verification", json={}, headers=SRE).json()
    assert ver["cause_removed"] is True and ver["symptom_resolved"] is True and ver["simulated"] is True
    done = api.post(f"/api/incidents/{v['id']}/closure", json={"rationale": "recovered"}, headers=SRE)
    assert done.status_code == 200 and done.json()["budget_consumed_pct"] == pytest.approx(1.64, abs=0.01)
    t = types(api, v["id"])
    assert t.count("action_executed") == 1 and t.count("action_replayed") == 1
    assert "closure_refused" in t and "action_refused" in t and t[-1] == "incident_resolved"
    assert api.get(f"/api/incidents/{v['id']}").json()["status"] == "RESOLVED"


def test_emergency_change_needs_a_human(api):
    v = inject(api, "F")
    rb = action(v, "roll_back")
    r = execute(api, v, rb)
    assert r.status_code == 409 and r.json()["error"] == "RECENT_HUMAN_CHANGE"
    denied = approve(api, v, rb, role="eng-manager")
    assert denied.status_code == 409 and denied.json()["error"] == "APPROVAL_REQUIRED"
    assert approve(api, v, rb).status_code == 200
    assert execute(api, v, rb).status_code == 202


def test_args_hash_binds_the_approval(api):
    v = inject(api, "A")
    rb = action(v, "roll_back")
    r = approve(api, v, {**rb, "args_hash": "0" * 64})
    assert r.status_code == 409 and r.json()["error"] == "APPROVAL_REQUIRED"
    assert r.json()["detail"]["expected_args_hash"] == rb["args_hash"]


def test_self_heal_refuses_out_of_band_and_git_path_recovers(api):
    v = inject(api, "G")
    assert v["status"] == "ESCALATED"
    r = execute(api, v, action(v, "roll_back"))
    assert r.status_code == 409 and r.json()["error"] == "SELF_HEAL_CONFLICT"
    resumed = api.post(f"/api/incidents/{v['id']}/resume", json={"rationale": "taking over"}, headers=SRE)
    assert resumed.status_code == 200
    pr = action(api.get(f"/api/incidents/{v['id']}").json(), "open_revert_pr")
    r = execute(api, v, pr, key="k-pr-unapproved")  # #54: every R11 Git remediation waits for a human (L1)
    assert r.status_code == 409 and r.json()["error"] == "APPROVAL_REQUIRED"
    assert approve(api, v, pr).status_code == 200
    assert execute(api, v, pr).status_code == 202
    drain()
    v2 = api.get(f"/api/incidents/{v['id']}").json()
    assert [s["step"] for s in v2["saga"]][-1] == "synced"
    approved = next(s for s in v2["saga"] if s["step"] == "approved")
    assert approved["ref"] == "sre-demo (sre-oncall)" and approved["rationale"] == "reviewed"
    ver = api.post(f"/api/incidents/{v['id']}/verification", json={}, headers=SRE).json()
    assert ver["recovered"] is True


def test_failed_remediation_never_loops(api):
    v = inject(api, "H")
    assert v["status"] == "ESCALATED" and [a["action"] for a in v["plan"]["actions"]] == ["escalate"]
    r = api.post(f"/api/incidents/{v['id']}/actions",
                 json={"plan_id": v["plan"]["id"], "action_id": "ACT-99", "idempotency_key": "x"}, headers=SRE)
    assert r.status_code == 404 and r.json()["error"] == "UNKNOWN_REFERENCE"
    assert api.get(f"/api/history/{v['id']}").status_code == 200


def test_quarantine_needs_approval_then_recovers(api):
    v = inject(api, "E")
    q = action(v, "quarantine")
    r = execute(api, v, q)
    assert r.status_code == 409 and r.json()["error"] == "APPROVAL_REQUIRED"
    approve(api, v, q, role="platform-engineer")
    assert execute(api, v, q).status_code == 202
    drain()
    assert api.post(f"/api/incidents/{v['id']}/verification", json={}, headers=SRE).json()["recovered"] is True


def test_kill_switch_stops_execution(api, monkeypatch):
    v = inject(api, "A")
    rb = action(v, "roll_back")
    approve(api, v, rb)
    real = main.config.load

    def load(name):
        cfg = real(name)
        if name == "agent":
            cfg = {**cfg, "autonomy": {**cfg.get("autonomy", {}), "kill_switch": True}}
        return cfg

    monkeypatch.setattr(main.config, "load", load)
    r = execute(api, v, rb)
    assert r.status_code == 409 and r.json()["error"] == "KILL_SWITCH_ON"


def test_declined_attribution_takes_a_human_correction(api):
    v = inject(api, "D")
    assert v["status"] == "NEEDS_REVIEW"
    bad = api.post(f"/api/incidents/{v['id']}/attribution",
                   json={"decision": "correct", "object_kind": "DestinationRule", "object_name": "no-such-thing",
                         "field": "x", "role": "service-owner", "actor": "owner"})
    assert bad.status_code == 404
    obj = v["candidates"][0]["object"].split("/", 1)
    ok = api.post(f"/api/incidents/{v['id']}/attribution",
                  json={"decision": "correct", "object_kind": obj[0], "object_name": obj[1],
                        "field": v["candidates"][0]["field"], "role": "service-owner", "actor": "owner"})
    assert ok.status_code == 200
    v2 = api.get(f"/api/incidents/{v['id']}").json()
    assert v2["status"] == "ATTRIBUTED" and v2["attribution"]["human"]["decision"] == "correct"


def test_simultaneous_submissions_have_one_effect(api):
    v = inject(api, "A")
    rb = action(v, "roll_back")
    approve(api, v, rb)
    codes: list[int] = []

    def go():
        codes.append(execute(api, v, rb, "same-key").status_code)

    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    drain()
    assert sorted(codes).count(202) == 1
    assert types(api, v["id"]).count("action_executed") == 1
