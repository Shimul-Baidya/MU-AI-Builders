"""R17: the worker runs separately; nothing queued is lost or applied twice; readiness tells the truth."""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="worker-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402
from worker import run as worker  # noqa: E402

SRE = {"x-actor": "sre-demo", "x-role": "sre-oncall"}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "w.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setenv("DISPATCH_INLINE", "0")  # API instances in the R17 setup
    return TestClient(main.app)


def queued_action(api) -> tuple[str, dict]:
    iid = api.post("/api/replays", json={"scenario": "A"}).json()["incident_ids"][0]
    v = api.get(f"/api/incidents/{iid}").json()
    act = next(a for a in v["plan"]["actions"] if a["action"] == "roll_back")
    api.post(f"/api/incidents/{iid}/approvals", json={"plan_id": v["plan"]["id"], "action_id": act["id"],
                                                       "decision": "approve", "args_hash": act["args_hash"]},
             headers=SRE)
    r = api.post(f"/api/incidents/{iid}/actions", json={"plan_id": v["plan"]["id"], "action_id": act["id"],
                                                         "idempotency_key": "w-key"}, headers=SRE)
    assert r.status_code == 202
    return iid, act


def executed(api, iid) -> list[dict]:
    return [e for e in api.get(f"/api/history/{iid}").json() if e["type"] == "action_executed"]


def test_with_the_worker_stopped_the_api_serves_and_the_action_waits(api):
    iid, _ = queued_action(api)
    ready = api.get("/api/readyz")
    assert ready.status_code == 200 and ready.json()["status"] == "degraded"
    assert ready.json()["checks"]["worker"] == "stale"
    status = api.get("/api/platform/status").json()
    assert status["queue"]["pending"] == 1 and "worker_stalled" in {a["name"] for a in status["alerts"]}
    assert api.get("/api/incidents").status_code == 200 and not executed(api, iid)

    assert worker.tick("worker@test") == 1  # the worker returns: queued work resumes
    assert len(executed(api, iid)) == 1
    assert api.get(f"/api/incidents/{iid}").json()["status"] == "VERIFYING"
    ready = api.get("/api/readyz").json()
    assert ready["status"] == "ready" and ready["checks"]["worker"] == "ok"
    assert api.get("/api/platform/status").json()["alerts"] == []


def test_a_dead_workers_claim_is_taken_over_after_the_lease(api):
    iid, _ = queued_action(api)
    assert len(main.store.outbox_claim("worker@dead")) == 1  # claimed, then the worker dies
    assert worker.tick("worker@b") == 0  # the lease still holds
    main.store._conn().execute("UPDATE outbox SET claimed_ts='2000-01-01T00:00:00.000Z'")
    assert worker.tick("worker@b") == 1
    [e] = executed(api, iid)
    assert e["payload"]["taken_over_from"] == "worker@dead" and e["payload"]["dispatcher"] == "worker@b"


def test_a_redelivered_message_is_applied_once(api):
    iid, _ = queued_action(api)
    msg = main.store.outbox_claim("worker@a")[0]
    assert worker.tick("worker@a") == 0  # nothing else queued
    main.store.outbox_done(msg["id"], error="crashed after applying")  # released for redelivery
    main.dispatch_pending("worker@a")
    main.store.outbox_add(iid, "remediation", msg["payload"])  # and delivered once more
    main.dispatch_pending("worker@b")
    assert len(executed(api, iid)) == 1 and main.store.outbox_pending() == 0


def test_every_response_names_the_instance_that_served_it(api):
    r = api.get("/api/healthz")
    assert r.headers["x-served-by"] == main.INSTANCE
