"""The fixtures and the organisers' cases agree, recomputed independently. No backend needed.

Run this first on a regenerated seed. If it fails, the data changed under us and the platform
tests in test_part1.py would fail for the wrong reason.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from . import oracle
from .paths import cases, fixture_file, load_cases

CASES = cases(1)
OBJECTIVE = float(load_cases(1).get("objective", 0.999))
READINGS = ("part1", "corrected")


def stated(actual: float, expected: float) -> bool:
    """Equal to the precision the case file states (0.007 means 0.0065 to 0.0075)."""
    exponent = Decimal(str(expected)).as_tuple().exponent
    return abs(actual - expected) <= 0.5 * 10.0 ** int(exponent) + 1e-12


def organisers_burn(actual: float, expected: float) -> bool:
    """The tolerance tests/check_cases.py uses: same at 1 decimal, or within 5 %."""
    return round(actual, 1) == round(expected, 1) or abs(actual - expected) < 0.05 * expected


def doc_for(case: dict, reading: str) -> dict:
    path = fixture_file(case["fixture"], reading)
    if not path.exists():
        pytest.skip(f"no {reading} fixture {path}")
    return oracle.load_cached(str(path))


def test_cases_file_found():
    assert CASES, "cases-part1.json not found: set CASES_DIR (see tests/acceptance/README.md)"


@pytest.fixture(params=CASES, ids=[c["id"] for c in CASES])
def case(request) -> dict:
    return request.param


@pytest.fixture(params=READINGS)
def reading(request) -> str:
    return request.param


def test_part1_numbers(case):
    m = oracle.measure(doc_for(case, "part1"))
    assert (m.requests, m.raw_errors) == (case["requests"], case["raw_errors"])
    for rule, n in case.get("excluded", {}).items():
        assert m.excluded[rule] == n, f"{rule} removes {m.excluded[rule]}, case says {n}"
    uv = case.get("user_visible")
    if uv:
        assert (m.errors, m.total) == (uv["errors"], uv["total"])
        assert stated(m.rate, uv["error_rate"]), f"rate {m.rate} vs {uv['error_rate']}"
        assert organisers_burn(m.burn(OBJECTIVE), uv["burn_rate"])


def test_corrected_numbers(case):
    corrected = case.get("corrected", {})
    if not ("excluded" in corrected or "user_visible" in corrected):
        pytest.skip("the case states no corrected counts")
    m = oracle.measure(doc_for(case, "corrected"))
    for rule, n in corrected.get("excluded", {}).items():
        assert m.excluded[rule] == n
    uv = corrected.get("user_visible", {})
    if uv:
        assert (m.errors, m.total) == (uv["errors"], uv["total"])
        assert organisers_burn(m.burn(OBJECTIVE), uv["burn_rate"])


def test_amplification_numbers(case):
    wanted = [(r, key, n) for r in READINGS for key, n in case.get(r, {}).items()
              if key in oracle.AMPLIFICATION_KEYS]
    if not wanted:
        pytest.skip("the case states no amplification numbers")
    for r, key, n in wanted:
        got = oracle.amplification(oracle.measure(doc_for(case, r)))[key]
        assert stated(got, n), f"{r} {key}: {got} vs {n}"


def test_metric_path_agrees_with_rows(case, reading):
    doc = doc_for(case, reading)
    m = oracle.measure(doc)
    assert oracle.metric_path(doc) == (m.errors, m.total), "Appendix A.3: the two paths disagree"


def test_counters_match_rows(case, reading):
    """Counters the statement names agree with the rows: retries, total attempts, shed."""
    doc = doc_for(case, reading)
    m = oracle.measure(doc)
    for name, n in case.get("metrics", {}).items():
        assert oracle.counter(doc, name) == n, f"{name} in the fixture differs from the case"
    checks = {
        "upstream_rq_retry": m.excluded["retried-attempt"],
        "upstream_rq_total": m.requests,
        "envoy_http_local_rate_limited": m.excluded["mesh-local-rate-limit"],
    }
    found = {k: oracle.counter(doc, k) for k in checks}
    for name, got in found.items():
        if got is not None:
            assert got == checks[name], f"{name}={got}, rows say {checks[name]}"


def test_ground_truth_present(case, reading):
    """What each behavioural check relies on is really in the fixture."""
    doc = doc_for(case, reading)
    if "attribution" in case:
        a = case["attribution"]
        hits = [r for r in oracle.revisions(doc)
                if (oracle.object_ref(r), r["field"], r["previous_value"], r["current_value"])
                == (a["object"], a["field"], a["previous_value"], a["current_value"])]
        assert len(hits) == 1, f"expected one revision {a['object']} {a['field']}"
        assert hits[0]["commit_sha"] == a["change_event"]
    if "change" in case:
        prefix = case["change"]["commit_message_prefix"]
        hits = [r for r in oracle.revisions(doc) if r["message"].startswith(prefix)]
        assert len({r["commit_sha"] for r in hits}) == 1, f"expected one {prefix} commit"
        ages = {round(oracle.age_minutes(doc, r)) for r in hits}
        assert ages == {case["change"]["minutes_before_02_05"]}
    if "controller" in case:
        healers = oracle.self_heal_controllers(doc)
        assert healers, "no self-healing controller in the fixture context"
        assert healers[0]["revert_within_seconds"] == case["controller"]["revert_within_seconds"]
    if "severity" in case:
        assert len(oracle.crashed_pods(doc)) == 1, "expected exactly one pod with ready=0"


def test_oracle_reproduces_the_worked_examples():
    """MASTER_PLAN 5.1's worked examples for the pool case come out of the oracle on this data:
    Part I tier 1 fires at 142x; corrected long window 11.8x, projected page 02:06:05;
    at a 99 % objective the burn is 14.2x and tier 1 stops firing."""
    pool = next((c for c in CASES if "attribution" in c), None)
    if pool is None:
        pytest.skip("no case names an attribution")
    tier1 = ("1h", "5m", 14.4)
    doc1 = doc_for(pool, "part1")
    m1 = oracle.measure(doc1)
    assert oracle.expected_tier(doc1, m1, OBJECTIVE, "part1", *tier1)["state"] == "FIRING"
    lower = oracle.expected_tier(doc1, m1, 0.99, "part1", *tier1)
    assert lower["state"] == "NOT_FIRING" and round(lower["burn_short"], 1) == 14.2
    docc = doc_for(pool, "corrected")
    tc = oracle.expected_tier(docc, oracle.measure(docc), OBJECTIVE, "corrected", *tier1)
    assert tc["state"] == "NOT_FIRING" and round(tc["burn_long"], 1) == 11.8
    assert tc["projected_fire_at"][11:19] == "02:06:05"
