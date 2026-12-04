"""Section 20 autonomy: held at L2, executed by the agent at L3 (#51); every Git remediation waits for a
human (#54, in test_commands); an approval request that times out escalates and never auto-approves.

Scenarios are picked by content (an active canary route, a held approval), never by record id.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="autonomy-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "autonomy.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setattr(main.sardar, "schedule", lambda *a, **k: None)
    return TestClient(main.app)


def with_agent_cfg(monkeypatch, level: str = "L1", **extra) -> None:
    """Change the agent config in memory only (POST /autonomy would write config/agent.yaml)."""
    real = main.config.load

    def load(name):
        cfg = real(name)
        if name == "agent":
            cfg = {**cfg, "autonomy": {**cfg.get("autonomy", {}), "default": level}}
            for section, values in extra.items():
                cfg[section] = {**cfg.get(section, {}), **values}
        return cfg

    monkeypatch.setattr(main.config, "load", load)


def replay(api, scenario: str) -> dict:
    r = api.post("/api/replays", json={"scenario": scenario, "reading": "part1"})
    return api.get(f"/api/incidents/{r.json()['incident_ids'][0]}").json()


def canary_case(api) -> dict:
    for scenario in "ABCDEFGH":
        view = replay(api, scenario)
        if any(a["action"] == "abort_canary" for a in (view.get("plan") or {}).get("actions") or []):
            return view
    pytest.skip("no scenario proposes a canary abort")


def history(api, iid: str) -> list[dict]:
    return api.get(f"/api/history/{iid}").json()


def test_the_agent_executes_at_L3_and_only_proposes_at_L2(api, monkeypatch):
    with_agent_cfg(monkeypatch, "L2")
    view = canary_case(api)
    act = next(a for a in view["plan"]["actions"] if a["action"] == "abort_canary")
    assert act["state"] == "HELD"
    api.post(f"/api/incidents/{view['id']}/agent/run", json={"adapter": "rules"})
    assert "action_requested" not in [e["type"] for e in history(api, view["id"])]  # L2: a human approves

    with_agent_cfg(monkeypatch, "L3")
    assert next(a for a in api.get(f"/api/incidents/{view['id']}").json()["plan"]["actions"]
                if a["id"] == act["id"])["state"] == "READY"
    api.post(f"/api/incidents/{view['id']}/agent/run", json={"adapter": "rules"})
    events = history(api, view["id"])
    requested = [e for e in events if e["type"] == "action_requested"]
    assert len(requested) == 1 and requested[0]["actor"] == "sardar"
    assert requested[0]["payload"]["action_id"] == act["id"]
    report = [e for e in events if e["type"] == "agent_report"][-1]["payload"]
    assert report["result"].startswith("executed at L3")


def test_the_per_hour_action_budget_stops_the_agent_acting(api, monkeypatch):
    with_agent_cfg(monkeypatch, "L3", budgets={"max_actions_per_hour": 0})
    view = canary_case(api)
    api.post(f"/api/incidents/{view['id']}/agent/run", json={"adapter": "rules"})
    events = history(api, view["id"])
    assert "action_requested" not in [e["type"] for e in events]
    assert "per-hour action budget" in [e for e in events if e["type"] == "agent_report"][-1]["payload"]["result"]


def test_a_git_remediation_is_never_executed_by_the_agent(api, monkeypatch):
    with_agent_cfg(monkeypatch, "L3")
    for scenario in "ABCDEFGH":
        view = replay(api, scenario)
        for a in (view.get("plan") or {}).get("actions") or []:
            if a["action"] == "open_revert_pr":
                assert a["state"] != "READY", f"{scenario}: a Git remediation is L1, a human confirms it"


def test_an_approval_request_that_times_out_escalates_and_never_auto_approves(api, monkeypatch):
    with_agent_cfg(monkeypatch, "L1", approvals={"timeout_minutes": 10})
    view = replay(api, "A")
    assert view["status"] == "AWAITING_APPROVAL"
    assert main.sweep_approval_timeouts(datetime.now(timezone.utc) + timedelta(minutes=5)) == 0
    assert main.sweep_approval_timeouts(datetime.now(timezone.utc) + timedelta(minutes=11)) == 1
    after = api.get(f"/api/incidents/{view['id']}").json()
    assert after["status"] == "ESCALATED"
    types = [e["type"] for e in history(api, view["id"])]
    assert "approval_granted" not in types and "action_requested" not in types
    escalated = [e for e in history(api, view["id"]) if e["type"] == "incident_escalated"][-1]["payload"]
    assert escalated["approval_timeout"] is True and "never auto-approved" in escalated["reason"]
    assert main.sweep_approval_timeouts(datetime.now(timezone.utc) + timedelta(minutes=30)) == 0  # once only


def test_an_answered_approval_request_does_not_time_out(api, monkeypatch):
    with_agent_cfg(monkeypatch, "L1", approvals={"timeout_minutes": 10})
    view = replay(api, "A")
    act = next(a for a in view["plan"]["actions"] if a["state"] == "HELD")
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "decision": "approve", "args_hash": act["args_hash"],
            "actor": "sre-demo", "role": "sre-oncall", "rationale": "reviewed"}
    assert api.post(f"/api/incidents/{view['id']}/approvals", json=body).status_code == 200
    assert main.sweep_approval_timeouts(datetime.now(timezone.utc) + timedelta(minutes=60)) == 0
