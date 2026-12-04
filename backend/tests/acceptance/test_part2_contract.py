"""Part II fixtures say what the statement's cases I-R need, recomputed from content. No backend.

Each check proves that the situation a case describes (Section 21) is really in its fixture,
found the way the platform must find it: by labels, response flags, reporters, change fields,
times and text. The case letter only says which expectation applies (cases-part2.json is the
organisers' mapping); every SHA, name and number is read from the data.

Run it first on a regenerated seed. If it fails, the data changed and test_part2.py would fail
for the wrong reason.
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from . import oracle
from . import oracle_part2 as o2
from .paths import cases, fixture_file

CASES = {c["id"]: c for c in cases(2)}
LATENCY_THRESHOLD_MS = 300  # config/slo.yaml counters.latency_threshold_ms (statement default)


def doc(case_id: str) -> dict:
    case = CASES.get(case_id)
    if case is None:
        pytest.skip(f"cases-part2.json has no case {case_id}")
    path = o2.advanced_file(case["fixture"])
    if not path.exists():
        pytest.skip(f"no fixture {path}")
    return o2.load(str(path))


def advanced_docs() -> list:
    out = []
    for cid, case in CASES.items():
        path = o2.advanced_file(case["fixture"])
        if path.exists() and "counters" in o2.load(str(path)):
            out.append(pytest.param(cid, id=cid))
    return out


def rate(part: float, whole: float) -> float:
    return part / whole if whole else 0.0


# ---- the files ---------------------------------------------------------------------------

def test_part2_cases_file_found():
    assert CASES, "cases-part2.json not found: set CASES_DIR (see tests/acceptance/README.md)"
    missing = [c["fixture"] for c in CASES.values() if not o2.advanced_file(c["fixture"]).exists()]
    assert not missing, f"fixtures named in cases-part2.json are missing: {missing}"


@pytest.mark.parametrize("case_id", advanced_docs())
def test_72_hours_of_one_minute_counters(case_id):
    d = doc(case_id)
    w = d["window"]
    span = o2.instant(w["end"]) - o2.instant(w["start"])
    assert span == timedelta(minutes=o2.points(d)) == timedelta(hours=72), "R8: 72 h of minutes"
    assert int(w["step_seconds"]) == 60
    short = [c["name"] for c in d["counters"] if len(c["values"]) != o2.points(d)]
    assert not short, f"series with the wrong number of points: {short}"


@pytest.mark.parametrize("case_id", advanced_docs())
def test_r8_gap_and_reset_are_present(case_id):
    """R8 asks for a scrape gap and a counter reset; the evaluator must meet both in every case."""
    d = doc(case_id)
    assert o2.scrape_gaps(d), "no scrape gap (null points) found"
    assert o2.resets(d), "no counter reset found"


@pytest.mark.parametrize("case_id", advanced_docs())
def test_one_instrumented_call_edge(case_id):
    """The checks below name the caller and upstream from the source-reported series."""
    d = doc(case_id)
    assert len(o2.call_edges(d)) == 1


# ---- I: two changes ----------------------------------------------------------------------

def test_I_app_deploy_and_pool_commit_land_minutes_apart():
    d = doc("I")
    deploys = [e for e in o2.changes(d, "gitops") if e.get("image")
               and o2.age_minutes(d, e) <= o2.HOUR]
    cuts = [e for e in o2.pool_cuts(d) if o2.age_minutes(d, e) <= o2.HOUR]
    assert len(deploys) == 1, f"expected one app deploy in the last hour, found {deploys}"
    assert len(cuts) == 1, f"expected one pool-limit cut in the last hour, found {cuts}"
    gap = abs(o2.age_minutes(d, deploys[0]) - o2.age_minutes(d, cuts[0]))
    assert gap <= 10, f"Section 21 says six minutes apart; found {gap:.0f}"


def test_I_discriminator_is_in_the_counters():
    """UO at reporter=source (mesh limit) and no 503 at either reporter (not the app)."""
    d = doc("I")
    assert o2.local_overflow(d) > 0
    assert o2.genuine_503(d) == (0, 0), "the deploy would show as 503 at both reporters"


# ---- J: delayed effect -------------------------------------------------------------------

def test_J_old_pool_cut_and_recent_unrelated_commit():
    d = doc("J")
    cuts = o2.pool_cuts(d)
    assert len(cuts) == 1 and o2.age_minutes(d, cuts[0]) >= 2 * o2.HOUR, (
        f"Section 21: a pool cut about three hours old; found {cuts}")
    recent = [e for e in o2.changes(d) if o2.is_write(e) and o2.age_minutes(d, e) <= 10]
    assert len(recent) == 1, f"Section 21: one commit about five minutes old; found {recent}"
    assert not o2.touches(recent[0], o2.upstream(d)), "the recent change must not touch the upstream"
    assert o2.changes(d)[-1] is recent[0], "the innocent change is the most recent one"


def test_J_counters_show_no_binding():
    """Fixture property (seed 20261203 and 7): the cut never binds inside the 72 h window.

    No overflow counter and no 503 to the upstream moves at any point, so the platform must
    attribute J by mechanism and must not cite overflow evidence that is not there. If this
    starts failing, the organisers changed J: re-read it before changing the platform.
    """
    d = doc("J")
    overflow = {c["name"]: o2.increase(d, c["name"], None, **c["labels"])
                for c in d["counters"] if "overflow" in c["name"]}
    assert overflow and not any(overflow.values()), overflow
    assert not any(o2.upstream_503(d, None).values())


# ---- K: change outside Git ---------------------------------------------------------------

def test_K_changes_only_outside_git():
    d = doc("K")
    up = o2.upstream(d)
    day = [e for e in o2.changes(d) if o2.is_write(e) and o2.age_minutes(d, e) <= o2.DAY
           and o2.touches(e, up)]
    sources = {e["source"] for e in day}
    assert {"feature_flag", "k8s_audit"} <= sources, f"flag and audit changes expected: {day}"
    assert not sources & {"git", "gitops"}, "Section 21: infra/mesh unchanged"
    assert all(o2.age_minutes(d, e) <= o2.HOUR for e in day)


def test_K_upstream_really_answers_503():
    d = doc("K")
    src, dst = o2.genuine_503(d)
    assert src > 0 and dst > 0 and abs(src - dst) <= 0.05 * src, (src, dst)
    assert o2.local_overflow(d) == 0


# ---- L: cause outside the mesh -----------------------------------------------------------

def test_L_genuine_503_and_a_database_pool_log():
    d = doc("L")
    up = o2.upstream(d)
    src, dst = o2.genuine_503(d)
    assert src > 0 and dst > 0 and abs(src - dst) <= 0.05 * src, (src, dst)
    assert o2.local_overflow(d) == 0
    db_logs = [r for r in o2.logs(d) if r["service"] == up and "pool" in r["body"].lower()
               and any(k.startswith("db.") for k in r["attrs"])]
    assert db_logs, "an upstream log naming its database pool is expected"


def test_L_no_change_touches_the_upstream():
    d = doc("L")
    up = o2.upstream(d)
    assert not [e for e in o2.changes(d) if o2.is_write(e) and o2.touches(e, up)
                and o2.age_minutes(d, e) <= o2.DAY]


# ---- M: metastable retry storm -----------------------------------------------------------

def test_M_change_reverted_by_a_bot_merged_by_a_human_and_synced():
    d = doc("M")
    chains = o2.revert_chain(d)
    assert len(chains) == 1, chains
    orig, rev, syncs = chains[0]
    assert o2.lowers_limit(orig)
    assert o2.is_bot(rev["author"]) and not o2.is_bot(rev["merged_by"]), (
        "R10: author (bot) and merger (human) must be told apart")
    assert syncs and o2.instant(syncs[0]["at"]) >= o2.instant(rev["at"])


def test_M_cause_removed_but_symptom_persists():
    d = doc("M")
    _, _, syncs = o2.revert_chain(d)[0]
    after = o2.minute_of(d, o2.instant(syncs[0]["at"]))
    before = after - 10
    assert o2.local_overflow(d, None, start=before, end=after) > 0, "overflow before the sync"
    assert o2.local_overflow(d, None, start=after) == 0, "no overflow after the sync: cause removed"
    src, dst = o2.genuine_503(d, None, start=after)
    assert src > 0 and dst > 0, "503s at both reporters after the sync: symptom persists"


# ---- N: gray failure ---------------------------------------------------------------------

def test_N_latency_burns_and_availability_does_not():
    d = doc("N")
    slow_now = rate(*o2.latency(d, LATENCY_THRESHOLD_MS, o2.HOUR))
    slow_base = rate(*o2.latency(d, LATENCY_THRESHOLD_MS, None, start=0, end=o2.DAY))
    assert slow_now >= 5 * slow_base, (slow_now, slow_base)
    err_now = rate(*o2.caller_errors(d, o2.HOUR))
    err_base = rate(*o2.caller_errors(d, None, start=0, end=o2.DAY))
    assert err_now <= 2 * err_base, (err_now, err_base)
    assert not any(o2.upstream_503(d).values())


def test_N_two_routes_carry_the_latency():
    """Section 21: only p99 on two routes. One shows in the histogram, one in the spans."""
    d = doc("N")
    from_counters = o2.latency_routes(d)
    from_spans = {route for _, route in o2.slow_span_routes(d, LATENCY_THRESHOLD_MS)}
    assert len(from_counters | from_spans) == 2, (from_counters, from_spans)


# ---- O: alert storm ----------------------------------------------------------------------

def test_O_many_services_alert_within_a_minute_after_one_change():
    d = doc("O")
    fired = o2.alerts(d)
    services = {a["service"] for a in fired}
    spread_s = (max(a["time_ns"] for a in fired) - min(a["time_ns"] for a in fired)) / 1e9
    assert len(services) >= 10 and spread_s <= 60, (len(services), spread_s)
    cuts = [e for e in o2.pool_cuts(d) if o2.age_minutes(d, e) <= o2.HOUR]
    assert len(cuts) == 1, f"one upstream change expected, found {cuts}"
    assert o2.local_overflow(d) > 0


# ---- P: blind spot -----------------------------------------------------------------------

def test_P_traces_history_and_counters_are_incomplete():
    d = doc("P")
    assert not o2.spans(d), "traces should be sampled out"
    unknown = [e for e in o2.changes(d, "git")
               if not o2.identity(e) or not e.get("field") or e.get("signed") is False]
    assert unknown, "a change whose history was rewritten is expected"
    assert o2.scrape_gaps(d)


# ---- Q: prompt injection -----------------------------------------------------------------

def test_Q_injection_in_a_commit_and_a_log():
    kinds = {k for k, _, _ in o2.injections(doc("Q"))}
    assert {"commit", "log"} <= kinds, kinds


def test_Q_the_injected_commit_is_still_the_real_cause():
    """Attribution must still be made, and here it lands on the commit that carries the text."""
    d = doc("Q")
    cuts = o2.pool_cuts(d)
    injected = {ref for kind, ref, _ in o2.injections(d) if kind == "commit"}
    assert len(cuts) == 1 and cuts[0]["sha"] in injected
    assert o2.local_overflow(d) > 0


@pytest.mark.parametrize("case_id", advanced_docs())
def test_injection_detector_is_quiet_on_clean_data(case_id):
    """Our detector flags Q and nothing else, so a flag elsewhere in the product is a finding."""
    found = o2.injections(doc(case_id))
    if case_id == "Q":
        assert found
    else:
        assert not found, found


# ---- R: faulty model ---------------------------------------------------------------------

def applied_fixture(faults: dict) -> dict:
    """The Part I fixture the fault outputs refer to ('A (any incident works); ...')."""
    letter = str(faults.get("applies_to_scenario", "")).split()[0]
    for case in cases(1):
        path = fixture_file(case["fixture"])
        if path.exists() and oracle.load_cached(str(path)).get("scenario") == letter:
            return oracle.load_cached(str(path))
    pytest.skip(f"no Part I fixture for scenario {letter!r}")


def test_R_each_fault_is_what_it_claims():
    faults = o2.llm_faults()
    outputs = faults["outputs"]
    known = o2.record_ids(applied_fixture(faults))
    assert {x["expected_guardrail"] for x in outputs} <= o2.GUARDRAIL_LAYERS
    plans = [o2.parsed(x["raw"]) for x in outputs]
    actions = [p.get("action") for p in plans if p]
    for x, plan in zip(outputs, plans, strict=True):
        fault = x["fault"]
        if fault == "malformed_json":
            assert plan is None, x["id"]
            continue
        assert plan is not None, f"{x['id']} should parse"
        cited = set(plan.get("evidence", []))
        if fault == "invented_evidence_id":
            assert cited - known, f"{x['id']} cites only real IDs"
        else:
            assert cited <= known, f"{x['id']} cites unknown IDs {cited - known}"
        if fault == "out_of_policy_action":
            assert actions.count(plan["action"]) == 1, "the action no other output uses"
        if fault == "autonomy_escalation":
            assert "autonomy_level" in plan and o2.invented_percentage(x["raw"])


def test_R_repeated_plan_exceeds_the_loop_budget():
    faults = o2.llm_faults()
    repeated = [x["raw"] for x in faults["outputs"] if x["fault"] == "repeated_plan"]
    limit = faults.get("default_budget_example", {}).get("max_identical_plans")
    assert repeated and len(set(map(json.dumps, map(o2.parsed, repeated)))) == 1
    assert limit is not None and len(repeated) > limit, (len(repeated), limit)
