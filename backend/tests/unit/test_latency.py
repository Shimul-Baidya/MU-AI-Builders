"""R8: the latency SLI from histogram buckets (scenario N, gray failure).

good = bucket le=<threshold>, total = +Inf; its ladder is evaluated like the availability ladder of the same
incident (same window, same reading); resets count from zero; gaps are no data; low traffic never pages;
threshold and objective come from config, so changing them recomputes without re-ingest.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from adapters.advanced import step_increases
from core.model import Histogram
from core.pipeline import latency_of
from core.slo import latency

LADDER = [{"tier": 1, "long": "1h", "short": "5m", "factor": 14.4, "action": "page"},
          {"tier": 4, "long": "3d", "short": "6h", "factor": 1, "action": "page"}]
END = datetime(2026, 12, 2, 20, 5, tzinfo=timezone.utc)
START = END - timedelta(minutes=5)


def hist(per_minute: list[tuple[float, float]], route: str = "/v1/payments/charge",
         threshold: str = "300") -> Histogram:
    """per_minute: (requests at or under the threshold, all requests) for each minute."""
    return Histogram(name="istio_request_duration_milliseconds",
                     labels={"reporter": "destination", "destination_service": "payments-api", "route": route},
                     step_seconds=60,
                     buckets={threshold: [g for g, _ in per_minute], "+Inf": [t for _, t in per_minute]})


def run(h: list[Histogram], reading: str = "part1", objective: float = 0.99, threshold: float = 300,
        min_requests: float = 100):
    return latency.evaluate(h, service="payments-api", threshold_ms=threshold, objective=objective,
                            ladder=LADDER, min_requests=min_requests, window_start=START, window_seconds=300,
                            reading=reading)


GRAY = [(990.0, 1000.0)] * 120 + [(780.0, 1000.0)] * 5  # 1 % slow for 2 h, then 22 % slow for 5 minutes


def test_step_increases_count_a_reset_from_zero_and_leave_a_gap_out():
    assert step_increases([10, 15, 3, 8]) == [None, 5.0, 3.0, 5.0]  # 15 -> 3 is a reset: 3 new requests
    assert step_increases([10, None, 20, 25]) == [None, None, None, 5.0]  # nothing counted across the gap


def test_gray_failure_pages_on_latency_with_the_baseline_shown():
    r = run([hist(GRAY)])
    assert r.sli == 0.78 and r.total == 5000
    t1 = r.ladder[0]
    assert t1.state == "FIRING" and round(t1.burn_short, 1) == 22.0
    assert r.ladder[1].state == "INSUFFICIENT_DATA"  # part1: the 6 h short window is longer than the window
    assert r.baseline["minutes"] == 120 and round(r.baseline["slow_share"], 4) == 0.01


def test_corrected_reading_projects_instead_of_firing():
    t1 = run([hist(GRAY)], reading="corrected").ladder[0]
    assert t1.state == "PROJECTED" and t1.projected_fire_at > END


def test_normal_latency_does_not_page():
    assert run([hist([(990.0, 1000.0)] * 125)]).firing == []


def test_low_traffic_never_pages():
    r = run([hist([(5.0, 10.0)] * 10)])  # half the requests slow, but only 50 in the window
    assert r.firing == [] and "low-traffic guard" in r.ladder[0].assumption


def test_no_bucket_at_the_threshold_is_said_not_guessed():
    r = run([hist(GRAY, threshold="250")])
    assert r.ladder == [] and r.missing == "no histogram bucket at le=300 ms"


def test_routes_are_listed_slowest_first():
    r = run([hist([(1000.0, 1000.0)] * 125, route="/v1/payments/refund"), hist(GRAY)])
    assert [x["route"] for x in r.routes] == ["/v1/payments/charge", "/v1/payments/refund"]


def test_objective_and_threshold_come_from_config():
    class B:  # the stored observations; only the config changes between the two evaluations
        histograms = [hist(GRAY)]
        window_start, window_seconds = START, 300

    def cfg(objective):
        return {"burn_rate_ladder": LADDER,
                "counters": {"latency_threshold_ms": 300, "latency_objective": objective, "min_requests": 100}}

    assert latency_of(B, cfg(0.99), "payments-api", "part1").firing
    assert not latency_of(B, cfg(0.9), "payments-api", "part1").firing  # 22 % slow is 2.2x of a 10 % budget
    unset = latency_of(B, {"counters": {}}, "payments-api", "part1")
    assert unset.ladder == [] and "latency_objective" in unset.missing


def test_the_measured_long_window_is_shown_beside_the_assumption():
    """#76: under part1 the 5-minute burn is carried into the 1 h window; the real 1 h burn is shown too."""
    t1 = run([hist(GRAY)]).ladder[0]
    m = run([hist(GRAY)]).measured[1]
    assert round(m["burn_long"], 2) == 2.75  # 55 min at 1 % + 5 min at 22 % over the real hour
    assert t1.state == "FIRING" and "measured over the real 1h: 2.7x" in t1.assumption
