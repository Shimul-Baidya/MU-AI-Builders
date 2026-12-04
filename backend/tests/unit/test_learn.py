"""R14 Learn: "one later decision visibly changed by an earlier correction", and a post-incident review
built from the events. The declined incident is found by content (attribution state NEEDS_REVIEW with a
recorded change), never by scenario letter or record id."""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(prefix="learn-tests-"), "import.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from adapters.remediation.simulated_cluster import SimulatedCluster  # noqa: E402
from adapters.store.sqlite import SqliteStore  # noqa: E402

OWNER = {"actor": "owner-demo", "role": "service-owner"}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    store = SqliteStore(tmp_path / "learn.db")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "cluster", SimulatedCluster(store))
    monkeypatch.setattr(main.sardar, "schedule", lambda *a, **k: None)
    return TestClient(main.app)


def replay(api, scenario: str, **extra) -> dict:
    r = api.post("/api/replays", json={"scenario": scenario, "reading": "part1", **extra})
    assert r.status_code in (200, 201), r.text
    return api.get(f"/api/incidents/{r.json()['incident_ids'][0]}").json()


def declined_case(api) -> tuple[str, dict, str, dict]:
    for scenario in "ABCDEFGH":
        view = replay(api, scenario)
        changes = [(k, e) for k, e in view["evidence"].items() if e["kind"] == "change" and e["raw"].get("field")]
        if view["attribution"]["state"] == "NEEDS_REVIEW" and changes:
            return scenario, view, *changes[0]
    pytest.skip("no scenario declines with a recorded change")


def test_an_earlier_correction_visibly_changes_a_later_decision(api):
    scenario, first, change_id, change = declined_case(api)
    kind, _, name = change["raw"]["object"].partition("/")
    r = api.post(f"/api/incidents/{first['id']}/attribution", json={
        "decision": "correct", "object_kind": kind, "object_name": name, "field": change["raw"]["field"],
        "rationale": "this change caused it; seen before", **OWNER})
    assert r.status_code == 200, r.text

    # the same failure observed again (a re-observed commit message makes it a new observation set)
    later = replay(api, scenario, overrides={"commit_messages": {change_id: (change["raw"]["message"] or "") + " "}})
    assert later["id"] != first["id"]
    att = later["attribution"]
    assert att["state"] == "ATTRIBUTED", "the declined decision now names the operator's cause"
    pick = next(c for c in later["candidates"] if c["id"] == att["candidate_id"])
    assert (pick["object"], pick["field"]) == (change["raw"]["object"], change["raw"]["field"])
    assert att["precedents"] and att["precedents"][0]["incident_id"] == first["id"]
    assert any("earlier correction" in u and first["id"] in u for u in att["unknowns"]), "the reuse is named"
    assert all(a["state"] != "READY" or a["action"] == "escalate" for a in later["plan"]["actions"]), (
        "a reused correction never skips the guards: any remediation waits for a human")

    # the earlier incident's own history is untouched (no retroactive change)
    again = api.get(f"/api/incidents/{first['id']}").json()
    assert again["attribution"]["precedents"] == []


def test_post_incident_review_is_built_from_the_events(api):
    view = replay(api, "A")
    pir = api.get(f"/api/incidents/{view['id']}/pir")
    assert pir.status_code == 200, pir.text
    body = pir.json()
    assert body["incident_id"] == view["id"] and body["timeline"]
    assert body["timeline"][0]["ts_bst"].endswith("+06:00")
    assert body["cause"]["object"] and body["impact"]["budget_consumed_pct"] is not None
    assert "## Timeline" in body["markdown"] and view["id"] in body["markdown"]
    assert api.get("/api/incidents/INC-NOPE/pir").status_code == 404
