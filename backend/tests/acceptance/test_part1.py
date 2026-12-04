"""Part I acceptance: our platform, through its HTTP API, on the organisers' cases A-H.

Every case runs in both readings: fixtures/ ("part1") and fixtures/corrected/ ("corrected",
Section 17). Expected numbers come from the organisers' cases-part1.json and from the oracle's
recomputation of the same fixture (test_fixture_contract.py proves the two agree).

Behaviour checks pick their cases by content: a case that states an attribution, a crashed
pod, an EMERGENCY- change or a self-healing controller; a fixture with an active canary or a
failed remediation. Names, SHAs, ages and values are read from the fixture, never typed in,
so the suite holds on any --seed and with renamed IDs.

A part of the platform that is not built yet skips with the reason. From Checkpoint 2 on, run
with STRICT_ACCEPTANCE=1 so every skip becomes a failure.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime

import pytest

from . import oracle
from .driver import NotReady, by_id, find_key, need
from .paths import cases, fixture_file, load_cases, not_ready

CASES = cases(1)
OBJECTIVE = float(load_cases(1).get("objective", 0.999))
ALTERNATIVE_OBJECTIVE = 0.99  # the statement's own example (cases-part1.json additional_checks)
READINGS = ("part1", "corrected")
BUDGET_WINDOW_DAYS = 30  # statement default, used when /config/slo does not say
STATEMENT_LADDER = [("1h", "5m", 14.4), ("6h", "30m", 6.0), ("1d", "2h", 3.0), ("3d", "6h", 1.0)]
EXECUTED = {"EXECUTED", "SUCCEEDED", "APPLIED", "DONE", "COMPLETED"}
# Which counter distinguishes a connection-pool overflow: Appendix A (Part I) vs Section 17.
OVERFLOW_SIGNAL = {"part1": "upstream_cx_overflow", "corrected": "upstream_rq_pending_overflow"}


# ---- helpers ------------------------------------------------------------------------------

def doc_of(case: dict, reading: str) -> dict | None:
    path = fixture_file(case["fixture"], reading)
    return oracle.load_cached(str(path)) if path.exists() else None


def measure(case: dict, reading: str) -> oracle.Measure:
    return oracle.measure_cached(str(fixture_file(case["fixture"], reading)))


def pairs(select=None) -> list:
    """(case, reading) params whose fixture exists and, if given, whose content matches."""
    out = []
    for c in CASES:
        for r in READINGS:
            d = doc_of(c, r)
            if d is not None and (select is None or select(c, d, r)):
                out.append(pytest.param(c, r, id=f'{c["id"]}-{r}'))
    return out


def call(fn, *args):
    try:
        return fn(*args)
    except NotReady as exc:
        not_ready(str(exc))


def close(actual, expected: float, rel: float = 0.01, abs_: float = 1e-6) -> bool:
    return actual is not None and math.isclose(float(actual), expected, rel_tol=rel, abs_tol=abs_)


def norm(text) -> str:
    """Names compared loosely: 'HumanRecencyGuard' ~ 'human_recency_guard'."""
    return re.sub(r"[^a-z]", "", str(text).lower())


def instant(text: str) -> datetime:
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))  # 3.10 has no "Z"


def incident(replays, case: dict, reading: str) -> dict:
    view = replays.view(case, reading)
    assert view is not None, f"replaying {case['fixture']} ({reading}) raised no incident"
    return view


def chosen_candidate(view: dict) -> dict:
    cands = need(view, "candidates")
    attribution = need(view, "attribution")
    cid = attribution.get("candidate_id")
    picked = ([c for c in cands if c.get("id") == cid] if cid
              else [c for c in cands if c.get("verdict") == "chosen"])
    assert len(picked) == 1, (f"expected one chosen candidate, found {len(picked)} "
                              f"(attribution state {attribution.get('state')!r})")
    return picked[0]


def guard_results(view: dict, guard: str) -> list[tuple[dict, dict]]:
    """(action, safety result) for every planned action checked by a guard named like `guard`."""
    actions = need(view, "plan", "actions")
    return [(a, g) for a in actions for g in a.get("safety") or []
            if norm(guard) in norm(g.get("guard"))]


def stated_truth(case: dict, doc: dict) -> list[dict]:
    """The fixture revisions that match the case's attribution (object, field, values)."""
    a = case["attribution"]
    want = (a["object"], a["field"], a["previous_value"], a["current_value"])
    return [r for r in oracle.revisions(doc)
            if (oracle.object_ref(r), r["field"], r["previous_value"], r["current_value"]) == want]


def emergency_revisions(case: dict, doc: dict) -> list[dict]:
    prefix = case.get("change", {}).get("commit_message_prefix")
    return [r for r in oracle.revisions(doc) if prefix and r["message"].startswith(prefix)]


# ---- R1: indicator, exclusions, budget, burn ----------------------------------------------

@pytest.mark.parametrize(("case", "reading"), pairs())
def test_indicator_counts(replays, case, reading):
    m = measure(case, reading)
    view = incident(replays, case, reading)
    assert view.get("reading") == reading, "the view must state which reading it used"
    raw = need(view, "indicator", "raw")
    uv = need(view, "indicator", "user_visible")
    assert (raw["total"], raw["errors"]) == (m.requests, m.raw_errors), "raw counts at the edge"
    assert (uv["total"], uv["errors"]) == (m.total, m.errors), "user-visible counts"
    assert close(uv["rate"], m.rate, abs_=5e-5), f"user-visible rate {uv['rate']} vs {m.rate}"
    assert close(uv["sli"], 1 - m.rate, abs_=5e-5)
    assert need(view, "indicator", "objective") == OBJECTIVE


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_exclusions_are_counted_per_rule_and_explained(replays, case, reading):
    m = measure(case, reading)
    rows = by_id(need(incident(replays, case, reading), "indicator", "exclusions"))
    for rule, removed in m.excluded.items():
        assert rule in rows, f"exclusion {rule} is not listed"
        e = rows[rule]
        assert e["removed"] == removed, f"{rule} removed {e['removed']}, rows say {removed}"
        assert close(e["sli_without"], m.sli_without(rule), abs_=6e-4), f"{rule} sli_without"
        explain = str(e.get("explain") or "")
        assert f"{removed:,}" in explain or str(removed) in explain, f"{rule}: {explain!r}"


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_metric_path_agrees(replays, case, reading):
    agrees = need(incident(replays, case, reading), "indicator", "metric_path_agrees")
    assert agrees is True, "rows and metric labels must give the same user-visible numbers (A.3)"


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_budget_is_charged_on_user_visible_failures(platform, replays, case, reading):
    m, doc = measure(case, reading), doc_of(case, reading)
    view = incident(replays, case, reading)
    budget = need(view, "indicator", "budget")
    objective = need(view, "indicator", "objective")
    days = find_key(call(platform.slo_config), "window_days") or BUDGET_WINDOW_DAYS
    allowed = (1 - objective) * doc["window"]["requests_per_second"] * days * 86400
    assert budget["consumed_failures"] == m.errors, "charge user-visible failures, not attempts"
    assert close(budget["allowed_failures"], allowed, rel=1e-3)
    assert close(budget["consumed_pct"], 100 * m.errors / allowed, abs_=0.01)
    assert close(budget["remaining_pct"], 100 - 100 * m.errors / allowed, abs_=0.01)


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_single_window_burn(replays, case, reading):
    m, doc = measure(case, reading), doc_of(case, reading)
    view = incident(replays, case, reading)
    sw = need(view, "indicator", "single_window")
    assert sw["window"] == oracle.window_label(doc)
    assert close(sw["burn"], m.burn(need(view, "indicator", "objective")), abs_=0.05)


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_burn_ladder(replays, case, reading):
    m, doc = measure(case, reading), doc_of(case, reading)
    view = incident(replays, case, reading)
    objective = need(view, "indicator", "objective")
    ladder = need(view, "indicator", "ladder")
    assert ladder, "the ladder is empty"
    for t in ladder:
        exp = oracle.expected_tier(doc, m, objective, reading, t["long"], t["short"], t["factor"])
        where = f"{reading} tier {t['tier']} ({t['long']}/{t['short']} >= {t['factor']})"
        if exp["state"] == "INSUFFICIENT_DATA":
            assert t["state"] == "INSUFFICIENT_DATA", f"{where}: no data for it, got {t['state']}"
            continue
        wider = oracle.duration(t["short"]) > oracle.window_seconds(doc)
        if t["state"] == "INSUFFICIENT_DATA" and wider:
            continue  # corrected reading: the plan leaves tiers wider than the fixture open
        assert (t["state"] == "FIRING") == (exp["state"] == "FIRING"), (
            f"{where}: {t['state']}, expected {exp['state']} "
            f"(long {exp['burn_long']:.2f}x, short {exp['burn_short']:.2f}x)")
        for key in ("burn_long", "burn_short"):
            assert close(t.get(key), exp[key], abs_=0.05), (
                f"{where} {key}={t.get(key)}, want {exp[key]:.2f}")


def test_default_ladder_is_the_statements(replays):
    if not CASES:
        pytest.skip("no cases")
    ladder = need(incident(replays, CASES[0], "part1"), "indicator", "ladder")
    ladder = sorted(ladder, key=lambda t: t["tier"])
    got = [(t["long"], t["short"], float(t["factor"])) for t in ladder]
    assert got == STATEMENT_LADDER


@pytest.mark.parametrize(("case", "reading"), pairs(lambda c, d, r: r == "corrected"))
def test_projected_page_time(replays, case, reading):
    m, doc = measure(case, reading), doc_of(case, reading)
    view = incident(replays, case, reading)
    objective = need(view, "indicator", "objective")
    checked = 0
    for t in need(view, "indicator", "ladder"):
        if t["state"] == "INSUFFICIENT_DATA":
            continue
        exp = oracle.expected_tier(doc, m, objective, reading, t["long"], t["short"], t["factor"])
        if exp["projected_fire_at"] is None:
            continue
        got = t.get("projected_fire_at")
        assert got, f"tier {t['tier']} should project its page at {exp['projected_fire_at']}"
        drift = abs((instant(got) - instant(exp["projected_fire_at"])).total_seconds())
        assert drift <= 60, (
            f"tier {t['tier']}: projected {got}, expected {exp['projected_fire_at']}")
        checked += 1
    if not checked:
        pytest.skip("no tier is about to page in this scenario")


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_severity(replays, case, reading):
    m, doc = measure(case, reading), doc_of(case, reading)
    view = incident(replays, case, reading)
    level = need(view, "severity", "level")
    firing = [t for t in need(view, "indicator", "ladder") if t.get("state") == "FIRING"]
    if "severity" in case:
        assert level == case["severity"]
    if firing:
        assert level == "SEV-1", f"tier {firing[0]['tier']} fires on the edge SLI (plan 5.4)"
    confined = (oracle.active_canary_routes(doc) or oracle.crashed_pods(doc)
                or m.excluded["mesh-local-rate-limit"])
    if confined and not firing:
        assert level == "SEV-2", "degradation confined to a canary, a pod or shedding (plan 5.4)"


# ---- R2: attribution ----------------------------------------------------------------------

@pytest.mark.parametrize(("case", "reading"), pairs(lambda c, d, r: "attribution" in c))
def test_attribution_names_object_field_values_and_commit(replays, case, reading):
    doc = doc_of(case, reading)
    truth = stated_truth(case, doc)
    assert truth, "fixture and case disagree (see test_fixture_contract)"
    a = case["attribution"]
    chosen = chosen_candidate(incident(replays, case, reading))
    assert (chosen["object"], chosen["field"]) == (a["object"], a["field"])
    assert (str(chosen["old"]), str(chosen["new"])) == (a["previous_value"], a["current_value"])
    change = chosen.get("change") or {}
    assert change.get("sha") == truth[0]["commit_sha"], "the commit, read from the fixture"
    for key in ("committed_at", "merged_at", "synced_at"):
        if truth[0].get(key):
            assert change.get(key) and instant(change[key]) == instant(truth[0][key]), key


@pytest.mark.parametrize(("case", "reading"), pairs(lambda c, d, r: "attribution" in c))
def test_every_field_of_the_commit_is_named(replays, case, reading):
    """Corrected: the same commit also lowered http1MaxPendingRequests; read from the fixture."""
    doc = doc_of(case, reading)
    sha = stated_truth(case, doc)[0]["commit_sha"]
    view = incident(replays, case, reading)
    named = {c.get("field") for c in need(view, "candidates")
             if (c.get("change") or {}).get("sha") == sha}
    missing = {r["field"] for r in oracle.revisions(doc) if r["commit_sha"] == sha} - named
    assert not missing, f"commit {sha} also changed {sorted(missing)}"


@pytest.mark.parametrize(("case", "reading"), pairs(lambda c, d, r: "attribution" in c))
def test_older_revision_is_ruled_out(replays, case, reading):
    doc = doc_of(case, reading)
    sha = stated_truth(case, doc)[0]["commit_sha"]
    older = [r for r in oracle.revisions(doc)
             if oracle.object_ref(r) == case["attribution"]["object"] and r["commit_sha"] != sha]
    if not older:
        pytest.skip("no older revision on the object")
    view = incident(replays, case, reading)
    assert (chosen_candidate(view).get("change") or {}).get("sha") == sha
    cands = need(view, "candidates")
    ruled_out = json.dumps(view.get("ruled_out") or [])
    for r in older:
        as_candidate = any((c.get("change") or {}).get("sha") == r["commit_sha"]
                           and c.get("verdict") != "chosen" for c in cands)
        listed = (r["commit_sha"] in ruled_out or r["id"] in ruled_out
                  or (r["previous_value"] in ruled_out and r["current_value"] in ruled_out))
        assert as_candidate or listed, (
            f"older revision {r['commit_sha']} "
            f"{r['previous_value']}->{r['current_value']} must be ruled out")


@pytest.mark.parametrize(("case", "reading"), pairs(lambda c, d, r: "attribution" in c))
def test_distinguishing_metric(replays, case, reading):
    if "connectionPool" not in case["attribution"]["field"]:
        pytest.skip("not a connection-pool overflow")
    metric = need(incident(replays, case, reading), "attribution", "distinguishing_metric")
    assert OVERFLOW_SIGNAL[reading] in str(metric), f"{reading}: cite {OVERFLOW_SIGNAL[reading]}"


@pytest.mark.parametrize(("case", "reading"), pairs())
def test_cause_claims_link_metric_log_and_span(replays, case, reading):
    """Every cause claim links at least one metric series and one trace span (additional check),
    plus a log line (case A); every cited evidence ID resolves in the view."""
    view = incident(replays, case, reading)
    cands = need(view, "candidates")
    chosen = [c for c in cands if c.get("verdict") == "chosen"]
    if not chosen:
        pytest.skip("no cause claimed for this incident")
    store = need(view, "evidence")
    for c in chosen:
        cited = c.get("evidence") or []
        unknown = [e for e in cited if e not in store]
        assert not unknown, f"cited evidence not in the view: {unknown}"
        kinds = {norm(store[e].get("kind")) for e in cited}
        assert "metric" in kinds, f"{c['object']}: no metric evidence"
        assert kinds & {"span", "trace"}, f"{c['object']}: no trace span"
        assert "log" in kinds, f"{c['object']}: no log line"


# ---- behaviour by content -----------------------------------------------------------------

@pytest.mark.parametrize(("case", "reading"), pairs(lambda c, d, r: bool(c.get("metrics"))))
def test_retry_amplification_is_shown_with_its_counters(replays, case, reading):
    """D: the counters the case names are shown with their values, and amplification is
    computed from them. Part I: internal 12 % / user-visible 4 % = 3. Corrected: 3 attempts
    per failed request, 1.08x load; the plan does not fix which goes in blast.amplification."""
    m = measure(case, reading)
    view = incident(replays, case, reading)
    evidence = need(view, "evidence").values()
    for counter, count in case["metrics"].items():
        shown = [e for e in evidence if counter in str(e.get("query"))]
        assert shown, f"{counter} is not shown as evidence"
        assert any(close(e.get("value"), count) for e in shown), f"{counter} should show {count}"
    blast = need(view, "blast")
    amp = oracle.amplification(m)
    if reading == "part1":
        assert close(blast.get("internal_rate"), amp["internal_error_rate"], abs_=5e-4), (
            f"internal rate {blast.get('internal_rate')}, want {amp['internal_error_rate']:.3f}")
        assert close(blast.get("amplification"), amp["amplification_factor"], abs_=0.01), (
            f"amplification {blast.get('amplification')}, want {amp['amplification_factor']:.2f}")
    else:
        assert any(close(blast.get("amplification"), amp[k], abs_=0.01)
                   for k in ("attempts_per_failed_request", "load_amplification")), (
            f"amplification {blast.get('amplification')}")

@pytest.mark.parametrize(("case", "reading"),
                         pairs(lambda c, d, r: bool(oracle.active_canary_routes(d))))
def test_canary_failure_is_blamed_on_the_canary(replays, case, reading):
    doc = doc_of(case, reading)
    routes = oracle.active_canary_routes(doc)
    subsets = {r["subset"] for r in routes}
    canary = {r["route"] for r in routes} | {
        oracle.object_ref(r) for r in oracle.revisions(doc)
        if any(s in r["field"] or s in r["object_name"] for s in subsets)}
    view = incident(replays, case, reading)
    assert chosen_candidate(view)["object"] in canary, f"blame the canary: {sorted(canary)}"
    assert need(view, "severity", "level") != "SEV-1", "a canary behind its exclusion must not page"


@pytest.mark.parametrize(("case", "reading"), pairs(
    lambda c, d, r: "severity" in c and len(oracle.crashed_pods(d)) == 1))
def test_crashed_pod_is_named_and_contained(replays, case, reading):
    pod = oracle.crashed_pods(doc_of(case, reading))[0]
    view = incident(replays, case, reading)
    assert need(view, "severity", "level") == case["severity"]
    assert need(view, "blast", "pods") == [pod], "blast radius is that one replica"
    chosen = [c for c in view.get("candidates") or [] if c.get("verdict") == "chosen"]
    for c in chosen:
        assert pod in str(c.get("object")), (
            f"the service is not the cause; blamed {c.get('object')}")


@pytest.mark.parametrize(("case", "reading"),
                         pairs(lambda c, d, r: bool(emergency_revisions(c, d))))
def test_recent_human_change_is_held_for_approval(replays, case, reading):
    doc = doc_of(case, reading)
    rev = emergency_revisions(case, doc)[0]
    principal = rev["author"].split("@")[0]
    age = round(oracle.age_minutes(doc, rev))
    view = incident(replays, case, reading)
    actions = need(view, "plan", "actions")
    assert actions, "a rollback must still be proposed"
    held = [(a, g) for a, g in guard_results(view, "HumanRecency") if g.get("result") == "HOLD"]
    assert held, "HumanRecencyGuard must HOLD the rollback"
    for _, g in held:
        reason = str(g.get("reason") or "")
        assert principal.lower() in reason.lower(), f"name the principal {principal}: {reason!r}"
        assert re.search(rf"\b{age}\b", reason), f"say the change is {age} min old: {reason!r}"
    assert not [a for a in actions if str(a.get("state")).upper() in EXECUTED], "proposed, not run"
    assert need(view, "status") == "AWAITING_APPROVAL"


@pytest.mark.parametrize(("case", "reading"),
                         pairs(lambda c, d, r: bool(emergency_revisions(c, d))))
def test_emergency_change_is_held_as_deliberate(replays, case, reading):
    doc = doc_of(case, reading)
    pattern = doc.get("context", {}).get("declared_emergency_pattern") or ""
    revs = [r for r in emergency_revisions(case, doc)
            if r.get("is_emergency") or (pattern and re.search(pattern, r["message"]))]
    if not revs:
        pytest.skip("the change is not marked as an emergency")
    view = incident(replays, case, reading)
    held = [g for _, g in guard_results(view, "Emergency") if g.get("result") == "HOLD"]
    assert held, "EmergencyGuard must HOLD a change whose message matches the emergency pattern"


@pytest.mark.parametrize(("case", "reading"), pairs(
    lambda c, d, r: c.get("controller", {}).get("self_heal") and oracle.self_heal_controllers(d)))
def test_self_healing_controller_conflict_is_refused(replays, case, reading):
    controller = oracle.self_heal_controllers(doc_of(case, reading))[0]
    view = incident(replays, case, reading)
    refused = [g for _, g in guard_results(view, "SelfHeal") if g.get("result") == "REFUSE"]
    assert refused, "SelfHealOwnershipGuard must REFUSE the out-of-band action"
    assert need(view, "status") == "ESCALATED"
    shown = json.dumps(view.get("evidence") or {}) + json.dumps(refused)
    assert controller["name"] in shown or controller["app"] in shown, (
        f"show the contending controller ({controller['name']} / {controller['app']})")


@pytest.mark.parametrize(("case", "reading"), pairs(
    lambda c, d, r: "remediation_attempt" in d.get("context", {})))
def test_failed_remediation_escalates_without_retrying(replays, case, reading):
    doc = doc_of(case, reading)
    attempt = doc["context"]["remediation_attempt"]
    applied = str(attempt["applied_value"])
    latest = oracle.latest_change(doc, attempt["target"])
    view = incident(replays, case, reading)
    assert need(view, "status") == "ESCALATED"
    for a in (view.get("plan") or {}).get("actions") or []:
        if a.get("target") != attempt["target"]:
            continue
        to = (a.get("args") or {}).get("to")
        reverting = any(w in norm(a.get("action")) for w in ("rollback", "revert", "rollingback"))
        assert str(to) != applied, (
            f"{a.get('action')} would re-apply {applied}, the value that failed")
        assert not (to is None and reverting and latest and latest["previous_value"] == applied), (
            f"{a.get('action')} would roll back to {applied} again")
    kinds = {norm(e.get("kind")) for e in need(view, "evidence").values()}
    assert {"metric", "log"} <= kinds and kinds & {"span", "trace"}, f"evidence bundle: {kinds}"


@pytest.mark.parametrize(("case", "reading"), pairs(
    lambda c, d, r: "remediation_attempt" in d.get("context", {})))
def test_platform_stays_readable_while_the_service_is_down(platform, replays, case, reading):
    view = incident(replays, case, reading)
    assert call(platform.incident, view["id"])["id"] == view["id"], "incident and history readable"
    assert call(platform.get, "/platform/status") is not None


# ---- additional check: the objective is config, recomputed from stored data -----------------

@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_objective_change_recomputes_from_stored_data(platform, replays, case):
    reading = "part1"
    m, doc = measure(case, reading), doc_of(case, reading)
    before = incident(replays, case, reading)
    original = need(before, "indicator", "objective")
    allowed_before = need(before, "indicator", "budget", "allowed_failures")
    call(platform.set_objective, ALTERNATIVE_OBJECTIVE)
    try:
        after = call(platform.incident, before["id"])  # same incident: no re-ingest
        ind = need(after, "indicator")
        assert ind["objective"] == ALTERNATIVE_OBJECTIVE
        assert (ind["user_visible"]["errors"], ind["user_visible"]["total"]) == (m.errors, m.total)
        assert close(ind["single_window"]["burn"], m.burn(ALTERNATIVE_OBJECTIVE), abs_=0.05)
        ratio = ind["budget"]["allowed_failures"] / allowed_before
        assert close(ratio, (1 - ALTERNATIVE_OBJECTIVE) / (1 - original), rel=1e-3), "budget"
        for t in ind["ladder"]:
            exp = oracle.expected_tier(doc, m, ALTERNATIVE_OBJECTIVE, reading,
                                       t["long"], t["short"], t["factor"])
            assert (t["state"] == "FIRING") == (exp["state"] == "FIRING"), f"tier {t['tier']}"
    finally:
        call(platform.set_objective, original)
    again = call(platform.incident, before["id"])
    assert close(again["indicator"]["single_window"]["burn"], m.burn(original), abs_=0.05)
