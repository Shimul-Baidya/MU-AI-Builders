"""R8: the latency SLI from histogram buckets, with its own burn-rate ladder.

good  = requests in the bucket whose upper bound is the configured threshold (counters.latency_threshold_ms,
        e.g. le="300"); total = the +Inf bucket; bad = total - good (never below zero).
burn  = bad rate / (1 - counters.latency_objective).

The ladder is evaluated exactly like the availability ladder of the same incident: the same decision window
and the same reading (config `reading`, see core.slo.burn), so "latency fires, availability does not" compares
like with like. The rest of the 72 h series is reported as the baseline: the share of requests slower than
the threshold before the decision window. The low-traffic guard (counters.min_requests) keeps the ladder from
paging when the decision window saw too few requests. Steps with no data (None) are left out, never zero.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime

from core.model import Histogram
from core.slo import burn
from core.timeutil import duration_seconds


@dataclass(frozen=True)
class LatencyResult:
    threshold_ms: float
    objective: float
    service: str | None
    good: float  # requests at or under the threshold in the decision window
    total: float
    routes: list[dict]  # per route in the decision window, slowest first
    ladder: list[burn.TierResult]
    baseline: dict | None = None  # {"good", "total", "slow_share", "minutes"} before the decision window
    missing: str | None = None  # why no SLI could be computed
    measured: dict | None = None  # tier -> {"burn_long", "burn_short"} on the real windows of the 72 h series

    @property
    def sli(self) -> float | None:
        return self.good / self.total if self.total else None

    @property
    def firing(self) -> list[burn.TierResult]:
        return [t for t in self.ladder if t.state == "FIRING"]


def _bound(le: str) -> float:
    return math.inf if str(le).strip().lower() in ("+inf", "inf") else float(le)


def _pair(h: Histogram, threshold: float) -> tuple[list, list] | None:
    keys = {}
    for k in h.buckets:
        try:
            keys[_bound(k)] = k
        except ValueError:
            continue
    if threshold not in keys or math.inf not in keys:
        return None
    return h.buckets[keys[threshold]], h.buckets[keys[math.inf]]


def _sum(xs: list) -> float:
    return float(sum(x for x in xs if x is not None))


def evaluate(histograms: list[Histogram], *, service: str | None, threshold_ms: float, objective: float,
             ladder: list[dict], min_requests: float, window_start: datetime, window_seconds: float,
             reading: str) -> LatencyResult | None:
    """None when the bundle has no latency histogram at all."""
    if not histograms:
        return None
    mine = [h for h in histograms if service and h.labels.get("destination_service") == service] or histograms
    served = [h for h in mine if h.labels.get("reporter", "destination") == "destination"] or mine
    pairs = [(h, p) for h in served if (p := _pair(h, threshold_ms))]
    if not pairs:
        return LatencyResult(threshold_ms, objective, service, 0.0, 0.0, [], [],
                             missing=f"no histogram bucket at le={threshold_ms:g} ms")
    step = pairs[0][0].step_seconds or 60
    n = max(1, int(window_seconds // step))

    length = min(len(p[1]) for _, p in pairs)
    per_step_good = [sum((p[0][-length:][i] or 0.0) for _, p in pairs) for i in range(length)]
    per_step_total = [sum((p[1][-length:][i] or 0.0) for _, p in pairs) for i in range(length)]

    good = total = base_good = base_total = 0.0
    base_minutes = 0
    routes = []
    for h, (g, t) in pairs:
        rg, rt = _sum(g[-n:]), _sum(t[-n:])
        good, total = good + rg, total + rt
        base_good, base_total = base_good + _sum(g[:-n]), base_total + _sum(t[:-n])
        base_minutes = max(base_minutes, len(t[:-n]) * step // 60)
        routes.append({"route": h.labels.get("route", ""), "good": rg, "total": rt,
                       "sli": min(1.0, rg / rt) if rt else None})
    routes.sort(key=lambda r: (r["sli"] is None, r["sli"] if r["sli"] is not None else 1.0))
    good = min(good, total)
    bad = total - good

    tiers = burn.evaluate(ladder, round(bad), round(total), window_start, window_seconds, objective, reading)
    measured: dict[int, dict] = {}
    for t, spec in zip(tiers, ladder, strict=True):
        ln, sn = int(duration_seconds(spec["long"]) // step), int(duration_seconds(spec["short"]) // step)
        if ln > length:
            continue
        lg, lt = sum(per_step_good[-ln:]), sum(per_step_total[-ln:])
        sg, st = sum(per_step_good[-sn:]), sum(per_step_total[-sn:])
        m = {"burn_long": burn.burn_factor(max(0.0, lt - lg) / lt, objective) if lt else 0.0,
             "burn_short": burn.burn_factor(max(0.0, st - sg) / st, objective) if st else 0.0}
        measured[t.tier] = m
    tiers = [replace(t, assumption=f"{t.assumption}; measured over the real {t.long}: "
                                   f"{measured[t.tier]['burn_long']:.1f}x")
             if t.tier in measured and t.burn_long is not None
             and abs(measured[t.tier]["burn_long"] - t.burn_long) > 0.05 * max(1.0, t.burn_long) else t
             for t in tiers]
    if total < min_requests:
        guard = f"low-traffic guard: {total:.0f} requests in the window < min_requests {min_requests:g}"
        tiers = [replace(t, state="NOT_FIRING", projected_fire_at=None, assumption=guard)
                 if t.state in ("FIRING", "PROJECTED") else t for t in tiers]
    baseline = None
    if base_total:
        baseline = {"good": base_good, "total": base_total, "minutes": base_minutes,
                    "slow_share": max(0.0, 1 - base_good / base_total)}
    return LatencyResult(threshold_ms, objective, service, good, total, routes, tiers, baseline, measured=measured)
