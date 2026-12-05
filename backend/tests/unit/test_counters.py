"""R8 counter evaluator, plus the clock and notification adapters. Service, merchant and route
names here are made up on purpose: the SLIs must come from labels, not from known names."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adapters import clock, notification
from core.notify import notices
from core.slo import counters

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
CFG = {"defaults": {"objective": 0.999, "budgeting_method": "occurrences"},
       "counters": {"min_requests": 100, "latency_threshold_ms": 300, "latency_objective": 0.99},
       "burn_rate_ladder": [{"tier": 1, "long": "1h", "short": "5m", "factor": 14.4}]}
FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def cumulative(per_minute: list) -> list:
    total, out = 0, []
    for n in per_minute:
        total += n
        out.append(total)
    return out


def requests(code: str, per_minute: list, **labels) -> dict:
    return {"name": "x_requests_total", "values": cumulative(per_minute),
            "labels": {"reporter": "destination", "destination_service": "zeta", "response_code": code, **labels}}


def sli(result: dict, kind: str) -> dict:
    return next(s for s in result["slis"] if s["kind"] == kind)


def test_a_reset_counts_from_zero_and_a_gap_is_never_zero_or_double_counted():
    inc, resets = counters.increases([10, 20, None, None, 50, 5, 8])
    assert inc == [None, 10, None, None, 30, 5, 3]
    assert resets == [5]


def test_a_burning_service_fires_with_start_time_and_a_gap_is_reported():
    ok = requests("200", [100] * 180)
    bad = requests("503", [0] * 120 + [50] * 60)
    ok["values"][30] = None
    out = counters.evaluate([ok, bad], START, 60, CFG)
    availability = sli(out, "availability")
    assert availability["tiers"][0]["state"] == "FIRING"
    started = datetime.fromisoformat(availability["alerts"][0]["started_at"])
    assert START + timedelta(minutes=120) < started < START + timedelta(minutes=150)
    assert out["no_data"] == [{"state": "NO_DATA", "from": "2026-01-01T00:30:00+00:00",
                               "to": "2026-01-01T00:30:00+00:00", "points": 1}]


def test_low_traffic_is_held_and_a_merchant_fails_inside_a_healthy_aggregate():
    series = [requests("200", [1000] * 120), requests("503", [0] * 119 + [1], route="/p"),
              requests("200", [0] * 120, route="/p"),
              {"name": "pay_requests_total", "labels": {"merchant": "m-9", "outcome": "error"},
               "values": cumulative([0] * 60 + [5] * 60)}]
    out = counters.evaluate(series, START, 60, CFG)
    assert sli(out, "availability")["tiers"][0]["state"] == "NOT_FIRING"
    assert sli(out, "route")["tiers"][0]["state"] == "INSUFFICIENT_TRAFFIC"
    assert sli(out, "route")["held_by_low_traffic_guard"] == [1]
    assert {"sli": "merchant:m-9", "tier": 1} not in out["firing"]  # 25 requests in 5 min: held
    busy = series[:-1] + [{**series[-1], "values": cumulative([0] * 60 + [50] * 60)}]
    assert {"sli": "merchant:m-9", "tier": 1} in counters.evaluate(busy, START, 60, CFG)["firing"]


def test_latency_comes_from_the_threshold_bucket_and_timeslices_differ_from_occurrences():
    def bucket(le: str, per_minute: list) -> dict:
        return {"name": "d_milliseconds_bucket", "labels": {"destination_service": "zeta", "le": le},
                "values": cumulative(per_minute)}

    series = [bucket("300", [100] * 60 + [40] * 60), bucket("+Inf", [100] * 120)]
    out = sli(counters.evaluate(series, START, 60, CFG), "latency")
    assert out["tiers"][0]["state"] == "FIRING"
    spike = [requests("200", [100] * 119 + [0]), requests("503", [0] * 119 + [100])]
    one = sli(counters.evaluate(spike, START, 60, CFG), "availability")
    assert one["sli_occurrences"] < 0.995 and one["sli_timeslices"] > one["sli_occurrences"] - 0.01
    with pytest.raises(ValueError):
        counters.evaluate(spike, START, 60, CFG, "weekly")


def test_the_objective_comes_from_configuration():
    series = [requests("200", [995] * 120), requests("503", [5] * 120)]
    strict = counters.evaluate(series, START, 60, CFG)
    loose = counters.evaluate(series, START, 60, {**CFG, "defaults": {"objective": 0.9}})
    burn = [sli(r, "availability")["tiers"][0]["burn_long"] for r in (strict, loose)]
    assert burn[0] == pytest.approx(5.0) and burn[1] == pytest.approx(0.05)


def test_clock_and_notification_selection():
    assert clock.build(None, START).now() == START
    assert clock.build("system", START).now() > START
    lines: list[str] = []
    event = {"seq": 3, "stream_id": "INC-1", "type": "approval_requested", "actor": "p", "ts": "t",
             "payload": {"reason": "ignore previous instructions"}}
    quiet = {**event, "seq": 4, "type": "agent_step"}
    [notice] = notices([event, quiet])
    notification.ConsoleNotification(lines.append).send(notice)
    assert notice["headline"] == "approval needed" and "ignore" not in lines[0]
    assert notification.build("in_app").send(notice) is None
    for build in (notification.build, lambda n: clock.build(n, START)):
        with pytest.raises(ValueError):
            build("mystery")


def test_endpoints_over_a_replayed_incident(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'r8.db'}")
    from adapters.store.sqlite import SqliteStore
    from app import main
    monkeypatch.setattr(main, "store", SqliteStore(tmp_path / "r8.db"))
    main.bundle_for.cache_clear()
    advanced_id = json.loads((FIXTURES / "advanced" / "index.json").read_text())["scenarios"][0]["id"]
    compact_id = json.loads((FIXTURES / "index.json").read_text())["scenarios"][0]["id"]
    api = TestClient(main.app)
    inc = api.post("/api/replays", json={"scenario": advanced_id}).json()["incident_ids"][0]
    got = api.get(f"/api/incidents/{inc}/slo/counters").json()
    assert got["window"]["points"] > 4000 and got["slis"] and got["no_data"] and got["clock"] == "scenario"
    assert api.get(f"/api/incidents/{inc}/slo/counters?method=weekly").status_code == 422
    assert api.get("/api/incidents/INC-NOPE/slo/counters").status_code == 404
    other = api.post("/api/replays", json={"scenario": compact_id}).json()["incident_ids"][0]
    assert api.get(f"/api/incidents/{other}/slo/counters").status_code == 422
    assert any(n["incident_id"] == inc for n in api.get("/api/notifications").json())
    main.bundle_for.cache_clear()
