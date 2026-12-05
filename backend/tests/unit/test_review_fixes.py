"""Fixes from the QA walk-through (EV-15, EV-18), found by content, never by record id.

#64 a rejected action shows REJECTED, and the incident waits for the other actions before NEEDS_REVIEW.
#65 B: the ruled-out "stable service is broken" states the stable failure rate, not a claim about its objective.
#47 D corrected: a tier projected beyond the paging horizon is named in the severity reason.
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="fixes-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402

SRE = {"actor": "sre-demo", "role": "sre-oncall"}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "fixes.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setattr(main.sardar, "schedule", lambda *a, **k: None)
    return TestClient(main.app)


def replay(api, scenario: str, reading: str = "part1") -> dict:
    iid = api.post("/api/replays", json={"scenario": scenario, "reading": reading}).json()["incident_ids"][0]
    return api.get(f"/api/incidents/{iid}").json()


def reject(api, view: dict, action: dict):
    body = {"plan_id": view["plan"]["id"], "action_id": action["id"], "decision": "reject",
            "args_hash": action["args_hash"], "rationale": "not this one", **SRE}
    return api.post(f"/api/incidents/{view['id']}/approvals", json=body)


def test_a_rejected_action_shows_rejected_and_the_incident_waits_for_the_rest(api):
    view = replay(api, "C")
    open_ = [a for a in view["plan"]["actions"] if a["state"] in ("HELD", "READY") and a["action"] != "escalate"]
    if len(open_) < 2:
        pytest.skip("this fixture's plan has a single action to decide")
    first, second = open_[0], open_[1]
    r = reject(api, view, first)
    assert r.status_code == 200 and second["id"] in r.json()["still_to_decide"]
    after = api.get(f"/api/incidents/{view['id']}").json()
    shown = {a["id"]: a for a in after["plan"]["actions"]}
    assert shown[first["id"]]["state"] == "REJECTED" and shown[first["id"]]["rationale"] == "not this one"
    assert after["status"] == view["status"], "another action is still to decide"
    for a in open_[1:]:
        reject(api, after, a)
    assert api.get(f"/api/incidents/{view['id']}").json()["status"] == "NEEDS_REVIEW"


def test_stable_traffic_is_described_by_its_measured_failure_rate(api):
    view = replay(api, "B")
    why = next(r["why"] for r in view["ruled_out"] if "stable service" in r["what"])
    assert "inside its objective" not in why and "stable traffic fails at" in why and "%" in why


def test_a_tier_projected_beyond_the_horizon_is_named(api):
    view = replay(api, "D", "corrected")
    later = [t for t in view["indicator"]["ladder"] if t["state"] == "PROJECTED"]
    if not later or view["severity"]["level"] == "SEV-1":
        pytest.skip("no tier projected beyond the paging horizon in this fixture")
    reason = view["severity"]["reason"]
    assert f"tier {later[0]['tier']} projected to page at" in reason and "below every page threshold" not in reason


def test_a_rejected_action_cannot_be_approved_again(api):
    """#64 (rest): after a rejection the same arguments cannot be approved; editing the plan proposes it again."""
    view = replay(api, "A", "corrected")
    act = next(a for a in view["plan"]["actions"] if a["state"] in ("HELD", "READY") and a["action"] != "escalate")
    assert reject(api, view, act).status_code == 200
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "decision": "approve",
            "args_hash": act["args_hash"], "rationale": "changed my mind", **SRE}
    r = api.post(f"/api/incidents/{view['id']}/approvals", json=body)
    assert r.status_code == 409 and r.json()["error"] == "ACTION_REJECTED"
