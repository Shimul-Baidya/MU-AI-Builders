"""Core unit tests: SLO numbers, attribution, safety chain, lifecycle, append-only store.

Expected numbers come from the statement (Section 13, Appendix C, Section 17) and
tests/acceptance/cases-part1.json; they are checked by value, never by record id.
"""

from __future__ import annotations

import copy
import sqlite3
from pathlib import Path

import pytest
import yaml

from adapters.fixtures import FixtureSource
from adapters.reasoning.rules import RulesReasoner
from adapters.store.sqlite import SqliteStore
from core import lifecycle
from core.pipeline import run

ROOT = Path(__file__).resolve().parents[3]
SLO = yaml.safe_load((ROOT / "config" / "slo.yaml").read_text())
AGENT = yaml.safe_load((ROOT / "config" / "agent.yaml").read_text())
SRC = FixtureSource(ROOT / "fixtures")
_cache: dict = {}


def view(scenario: str, reading: str = "part1", slo: dict | None = None) -> dict:
    key = (scenario, reading, id(slo))
    if key not in _cache:
        bundle, _ = SRC.load(scenario, reading)
        _cache[key] = run(bundle, slo or SLO, AGENT, reading, RulesReasoner()).view
    return _cache[key]


def chosen(v: dict) -> dict | None:
    return next((c for c in v["candidates"] if c["verdict"] == "chosen"), None)


def guard(v: dict, name: str, action: str | None = None) -> list[dict]:
    return [g for a in (v["plan"] or {}).get("actions", []) if action in (None, a["action"])
            for g in a["safety"] if g["guard"] == name]


# ---- R1 numbers -----------------------------------------------------------------------------

@pytest.mark.parametrize(("scenario", "reading", "errors", "total", "burn"), [
    ("A", "part1", 4260, 30000, 142.0),
    ("B", "part1", 181, 25920, 6.98),
    ("B", "corrected", 18, 25758, 0.70),
    ("C", "part1", 105, 21000, 5.0),
    ("D", "part1", 1200, 30000, 40.0),
    ("E", "part1", 12, 30000, 0.4),
])
def test_user_visible_counts_and_burn(scenario, reading, errors, total, burn):
    ind = view(scenario, reading)["indicator"]
    assert (ind["user_visible"]["errors"], ind["user_visible"]["total"]) == (errors, total)
    assert ind["single_window"]["burn"] == pytest.approx(burn, abs=0.01)
    assert ind["metric_path_agrees"] is True


@pytest.mark.parametrize(("scenario", "reading", "rule", "removed"), [
    ("B", "part1", "canary-route", 4080), ("B", "corrected", "canary-route", 4242),
    ("C", "part1", "mesh-local-rate-limit", 9000), ("D", "part1", "retried-attempt", 2400),
])
def test_each_exclusion_counts_and_explains(scenario, reading, rule, removed):
    e = {x["id"]: x for x in view(scenario, reading)["indicator"]["exclusions"]}[rule]
    assert e["removed"] == removed and f"{removed:,}" in e["explain"]


def test_objective_is_config_not_constant():
    slo = copy.deepcopy(SLO)
    slo["defaults"]["objective"] = 0.99
    ind = view("A", "part1", slo)["indicator"]
    assert ind["objective"] == 0.99
    assert ind["single_window"]["burn"] == pytest.approx(14.2, abs=0.01)
    assert ind["ladder"][0]["state"] != "FIRING"  # 14.2x < 14.4x: no page at 99 %


def test_corrected_reading_projects_the_page():
    tier1 = view("A", "corrected")["indicator"]["ladder"][0]
    assert tier1["state"] == "PROJECTED"  # not firing yet; the UI shows the projected page time
    assert tier1["projected_fire_at"].startswith("2026-12-03T02:06:05")


def test_disabling_an_exclusion_changes_the_indicator():
    slo = copy.deepcopy(SLO)
    for e in slo["exclusions"]:
        if e["id"] == "canary-route":
            e["enabled"] = False
    ind = view("B", "part1", slo)["indicator"]
    assert ind["user_visible"]["errors"] == 4261 and ind["user_visible"]["total"] == 30000


# ---- R2 attribution ---------------------------------------------------------------------------

@pytest.mark.parametrize("reading", ["part1", "corrected"])
def test_pool_overflow_is_attributed_by_mechanism(reading):
    v = view("A", reading)
    c = chosen(v)
    assert (c["object"], c["field"], c["old"], c["new"]) == (
        "DestinationRule/ledger-service", "trafficPolicy.connectionPool.tcp.maxConnections", "200", "20")
    raised = [x for x in v["candidates"] if x["old"] == "100" and x["new"] == "200"]
    assert raised and raised[0]["verdict"] == "ruled_out" and "wrong direction" in raised[0]["why"]


def test_corrected_commit_names_every_changed_field():
    fields = {c["field"].rsplit(".", 1)[-1]: c["verdict"] for c in view("A", "corrected")["candidates"]}
    assert fields.get("http1MaxPendingRequests") == "co-changed"


def test_retries_without_a_root_cause_decline():
    v = view("D")
    assert v["status"] == "NEEDS_REVIEW" and chosen(v) is None
    assert v["attribution"]["missing_evidence"]
    assert [c["verdict"] for c in v["candidates"]] == ["contributing"]
    assert v["blast"]["amplification"] == pytest.approx(3.0)


def test_crashed_pod_is_named_not_the_service():
    v = view("E")
    assert chosen(v)["object"].startswith("Pod/") and v["severity"]["level"] == "SEV-2"
    assert len(v["blast"]["pods"]) == 1


def test_canary_is_blamed_and_does_not_page():
    v = view("B")
    assert "canary" in chosen(v)["object"] and v["severity"]["level"] != "SEV-1"


def test_cited_evidence_exists():
    for scenario in "ABCEFGH":
        v = view(scenario)
        for cid in chosen(v)["evidence"]:
            assert cid in v["evidence"], (scenario, cid)


# ---- R4 safety chain ----------------------------------------------------------------------------

def test_recent_human_change_is_held_with_principal_and_age():
    holds = [g for g in guard(view("F"), "HumanRecencyGuard") if g["result"] == "HOLD"]
    assert holds and "tanvir.ahmed" in holds[0]["reason"] and "22 min" in holds[0]["reason"]
    assert [g for g in guard(view("F"), "EmergencyGuard") if g["result"] == "HOLD"]
    assert view("F")["status"] == "AWAITING_APPROVAL"


def test_self_healing_controller_refuses_out_of_band_but_allows_git():
    v = view("G")
    assert guard(v, "SelfHealOwnershipGuard", "roll_back")[0]["result"] == "REFUSE"
    assert guard(v, "SelfHealOwnershipGuard", "open_revert_pr")[0]["result"] == "PASS"
    assert v["status"] == "ESCALATED"


def test_failed_remediation_escalates_and_never_reapplies():
    v = view("H")
    assert v["status"] == "ESCALATED"
    applied = "0"
    for a in v["plan"]["actions"]:
        assert str(a["args"].get("to")) != applied


def test_kill_switch_drops_to_l0():
    agent = copy.deepcopy(AGENT)
    agent["autonomy"]["kill_switch"] = True
    bundle, _ = SRC.load("C", "part1")
    v = run(bundle, SLO, agent, "part1", RulesReasoner()).view
    assert v["agent"]["autonomy"] == "L0"
    assert all(a["state"] != "READY" for a in v["plan"]["actions"])


# ---- lifecycle and store ------------------------------------------------------------------------

def test_lifecycle_rejects_invalid_transitions():
    assert lifecycle.transition(None, "DETECTED") == "DETECTED"
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("DETECTED", "RESOLVED")
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("AWAITING_APPROVAL", "RESOLVED")


def test_events_are_append_only(tmp_path):
    store = SqliteStore(tmp_path / "t.db")
    store.append("INC-1", "incident_detected", {"status": "DETECTED"}, "test", "platform")
    conn = sqlite3.connect(tmp_path / "t.db")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE events SET type='x'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM events")
    assert len(store.stream("INC-1")) == 1
