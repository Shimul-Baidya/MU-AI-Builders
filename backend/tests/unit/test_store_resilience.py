"""R17 / 14C: the shared store under contention.

- Several processes (two API instances and the worker) may open a brand-new database at the same
  moment; none may crash with "database is locked".
- When the store cannot be written, an action is refused (503 STORE_UNAVAILABLE) and nothing is
  queued: a decision that cannot be recorded is never acted on. Reads keep working.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="store-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore, StoreUnavailable  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
SRE = {"x-actor": "sre-demo", "x-role": "sre-oncall"}
OPEN_AT_ONCE = """
import sys, time
sys.path.insert(0, sys.argv[1])
from adapters.store.sqlite import SqliteStore
while time.time() < float(sys.argv[3]):
    pass
SqliteStore(sys.argv[2]).beat("starter")
"""


def test_processes_opening_a_new_store_together_never_crash(tmp_path):
    for round_ in range(3):
        db = tmp_path / f"new-{round_}.db"
        start_at = str(time.time() + 0.5)  # every process opens the file at the same instant
        procs = [subprocess.Popen([sys.executable, "-c", OPEN_AT_ONCE, str(BACKEND), str(db), start_at],
                                  stderr=subprocess.PIPE, text=True) for _ in range(4)]
        errors = [p.communicate()[1] for p in procs if p.wait() != 0]
        assert not errors, errors[0].strip().splitlines()[-1]
        assert len(SqliteStore(db).heartbeats()) == 1


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "ops.db", busy_timeout_ms=200)  # a short wait keeps the test fast
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setattr(main.sardar, "schedule", lambda *a, **k: None)
    return TestClient(main.app)


def approved_action(api) -> tuple[dict, dict]:
    r = api.post("/api/replays", json={"scenario": "A", "reading": "part1"})
    view = api.get(f"/api/incidents/{r.json()['incident_ids'][0]}").json()
    act = next(a for a in view["plan"]["actions"] if a["state"] == "HELD")
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "decision": "approve",
            "args_hash": act["args_hash"], "actor": "sre-demo", "role": "sre-oncall", "rationale": "reviewed"}
    assert api.post(f"/api/incidents/{view['id']}/approvals", json=body).status_code == 200
    return view, act


def test_an_action_is_refused_while_the_store_cannot_be_written(api):
    view, act = approved_action(api)
    body = {"plan_id": view["plan"]["id"], "action_id": act["id"], "idempotency_key": "k-locked", "actor": "sre-demo"}
    url = f"/api/incidents/{view['id']}/actions"

    blocker = sqlite3.connect(main.store.path, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")  # another process holds the write lock past the timeout
    try:
        r = api.post(url, json=body, headers=SRE)
        assert r.status_code == 503 and r.json()["error"] == "STORE_UNAVAILABLE"
        assert "no action was executed or queued" in r.json()["message"] and r.headers["retry-after"]
        assert api.get("/api/readyz").status_code == 503  # the balancer stops sending writes here
        assert api.get(f"/api/incidents/{view['id']}").status_code == 200  # reads keep working
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()

    assert main.store.outbox_pending() == 0 and main.store.idem_get("k-locked") is None
    types = [e["type"] for e in main.store.stream(view["id"])]
    assert "action_requested" not in types and "action_executed" not in types

    r = api.post(url, json=body, headers=SRE)  # the store is back: the same request now goes through
    assert r.status_code == 202 and api.get("/api/readyz").status_code == 200


def test_a_failed_write_inside_a_transaction_leaves_nothing_behind(tmp_path):
    store = SqliteStore(tmp_path / "tx.db", busy_timeout_ms=100)
    with pytest.raises(StoreUnavailable), store.transaction():
        store.append("INC-T", "first", {}, "t", "test")
        store._conn().execute("INSERT INTO no_such_table VALUES (1)")  # an OperationalError mid-transaction
    assert store.stream("INC-T") == []
