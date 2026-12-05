"""R8 (plan 5.12): evaluate SLOs over cumulative counters (72 h of one-minute points).

Input is plain data: {"name", "labels", "values", "type"} per series; an adapter provides it.
Which SLIs exist comes from the labels alone, so renamed services, merchants and routes work.

Rules:
- increase = v[t] - v[t-1]; a drop is a counter reset, so the increase is the new value (marked).
- None is a scrape gap: no data, never zero and never "good". The first point after a gap counts
  from the last value seen before it, so that traffic is neither lost nor counted twice.
- A tier fires when its long AND short windows burn at or above its factor and both hold at least
  `min_requests` requests (low-traffic guard).
- Occurrences counts requests. Timeslices counts minutes: a minute with traffic is bad when its
  ratio is under the objective.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from core.timeutil import duration_seconds, to_utc_iso

METHODS = ("occurrences", "timeslices")


def increases(values: list) -> tuple[list[float | None], list[int]]:
    """(increase per point, indexes where the counter was reset)."""
    out: list[float | None] = []
    resets: list[int] = []
    last = None
    for i, v in enumerate(values):
        if v is None:
            out.append(None)
            continue
        if last is None:
            out.append(None)
        elif v < last:
            out.append(float(v))
            resets.append(i)
        else:
            out.append(float(v - last))
        last = v
    return out, resets


def _runs(flags: list[bool]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for i, on in enumerate(flags):
        if not on:
            continue
        if runs and i == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], i)
        else:
            runs.append((i, i))
    return runs


def _prefix(values: list) -> list[float]:
    out = [0.0]
    for v in values:
        out.append(out[-1] + (v or 0.0))
    return out


def _add(columns: list[list], n: int) -> list[float | None]:
    """Point-wise sum; a point is a gap when any of the series has no data there."""
    out: list[float | None] = []
    for i in range(n):
        cells = [c[i] if i < len(c) else None for c in columns]
        out.append(None if not cells or any(v is None for v in cells) else sum(cells))
    return out


def _is_5xx(labels: dict) -> bool:
    return str(labels.get("response_code", "")).startswith("5")


def _failed(labels: dict) -> bool:
    outcome = str(labels.get("outcome", "")).lower()
    return _is_5xx(labels) or "error" in outcome or "fail" in outcome


def slis(series: list[dict], cfg: dict) -> list[dict]:
    """The SLIs the labels allow: availability per service and per route, per merchant, latency."""
    defaults = cfg.get("defaults") or {}
    overrides = cfg.get("services") or {}
    counters_cfg = cfg.get("counters") or {}
    threshold = str(counters_cfg.get("latency_threshold_ms", 300))
    n = max((len(s.get("values") or []) for s in series), default=0)

    counters = [(dict(s.get("labels") or {}), str(s.get("name", "")), increases(s.get("values") or [])[0])
                for s in series if s.get("type", "counter") == "counter"]

    def objective(service: str | None) -> float:
        return float((overrides.get(service) or {}).get("objective", defaults.get("objective")))

    def make(kind: str, key: str, labels: dict, members: list, bad, target: float) -> dict | None:
        total = _add([m[2] for m in members], n)
        if not any(total):
            return None
        good = _add([m[2] for m in members if not bad(m[0])] or [[0.0 if t is not None else None for t in total]], n)
        good = [None if t is None or g is None else g for t, g in zip(total, good, strict=True)]
        total = [None if g is None else t for t, g in zip(total, good, strict=True)]
        return {"kind": kind, "key": key, "labels": labels, "objective": target, "good": good, "total": total}

    found: list[dict | None] = []
    requests = [c for c in counters if c[1].endswith("requests_total")]
    served = [c for c in requests if c[0].get("reporter") == "destination" and c[0].get("destination_service")]

    whole = [c for c in served if not ({"pod", "route"} & set(c[0]))]  # pod and route series break these down
    for svc in sorted({c[0]["destination_service"] for c in whole}):
        found.append(make("availability", f"availability:{svc}", {"service": svc},
                          [c for c in whole if c[0]["destination_service"] == svc], _is_5xx, objective(svc)))

    routed = [c for c in served if c[0].get("route")]
    for svc, route in sorted({(c[0]["destination_service"], c[0]["route"]) for c in routed}):
        members = [c for c in routed if (c[0]["destination_service"], c[0]["route"]) == (svc, route)]
        found.append(make("route", f"route:{svc} {route}", {"service": svc, "route": route}, members, _is_5xx,
                          objective(svc)))

    by_merchant = [c for c in requests if c[0].get("merchant")]
    for merchant in sorted({c[0]["merchant"] for c in by_merchant}):
        found.append(make("merchant", f"merchant:{merchant}", {"merchant": merchant},
                          [c for c in by_merchant if c[0]["merchant"] == merchant], _failed, objective(None)))

    buckets: dict[tuple, dict] = {}
    for labels, name, inc in counters:
        if name.endswith("_bucket") and "le" in labels:
            rest = {k: v for k, v in labels.items() if k != "le"}
            buckets.setdefault((name, tuple(sorted(rest.items()))), {})[str(labels["le"])] = inc
    for (name, key), by_le in sorted(buckets.items()):
        if threshold not in by_le or "+Inf" not in by_le:
            continue
        labels = dict(key)
        who = " ".join(str(labels[k]) for k in ("destination_service", "route") if k in labels) or name
        good, total = by_le[threshold], by_le["+Inf"]
        if any(total):
            found.append({"kind": "latency", "key": f"latency:{who}",
                          "labels": {"service": labels.get("destination_service"), "route": labels.get("route"),
                                     "threshold_ms": int(threshold)},
                          "objective": float(counters_cfg.get("latency_objective", 0.99)),
                          "good": [None if t is None or g is None else g for g, t in zip(good, total, strict=True)],
                          "total": [None if g is None else t for g, t in zip(good, total, strict=True)]})
    return [f for f in found if f]


def _evaluate_one(sli: dict, ladder: list[dict], min_requests: float, method: str, step: int, at) -> dict:
    good, total, target = sli["good"], sli["total"], sli["objective"]
    n, allowed = len(total), 1.0 - target
    bad = [None if t is None else max(0.0, t - g) for g, t in zip(good, total, strict=True)]
    slice_bad = [None if not t else float(g / t < target) for g, t in zip(good, total, strict=True)]
    p_total, p_bad = _prefix(total), _prefix(bad)
    p_has = _prefix([None if t is None else 1.0 for t in total])
    p_slice_bad, p_slices = _prefix(slice_bad), _prefix([None if s is None else 1.0 for s in slice_bad])

    def window(prefix: list[float], i: int, size: int) -> float:
        return prefix[i + 1] - prefix[max(0, i + 1 - size)]

    def burn(i: int, size: int) -> float | None:
        over, count = (p_slice_bad, p_slices) if method == "timeslices" else (p_bad, p_total)
        base = window(count, i, size)
        return None if not base else window(over, i, size) / base / allowed

    tiers, alerts, unguarded = [], [], []
    for t in ladder:
        long_pts = max(1, round(duration_seconds(t["long"]) / step))
        short_pts = max(1, round(duration_seconds(t["short"]) / step))
        factor, opened, state, would_page = float(t["factor"]), None, "NO_DATA", False
        b_long = b_short = None
        for i in range(n):
            b_long, b_short = burn(i, long_pts), burn(i, short_pts)
            no_data = not window(p_has, i, short_pts)
            raw = not no_data and b_long is not None and b_short is not None and min(b_long, b_short) >= factor
            quiet = min(window(p_total, i, long_pts), window(p_total, i, short_pts)) < min_requests
            would_page = would_page or raw
            fire = raw and not quiet
            state = "NO_DATA" if no_data else "INSUFFICIENT_TRAFFIC" if quiet else "FIRING" if fire else "NOT_FIRING"
            if fire and opened is None:
                opened = i
            elif not fire and opened is not None:
                alerts.append({"tier": int(t["tier"]), "started_at": at(opened), "cleared_at": at(i)})
                opened = None
        if opened is not None:
            alerts.append({"tier": int(t["tier"]), "started_at": at(opened), "cleared_at": None})
        if would_page and not any(a["tier"] == int(t["tier"]) for a in alerts):
            unguarded.append(int(t["tier"]))
        tiers.append({"tier": int(t["tier"]), "long": str(t["long"]), "short": str(t["short"]), "factor": factor,
                      "burn_long": b_long, "burn_short": b_short, "state": state,
                      "requests_long": window(p_total, n - 1, long_pts) if n else 0.0,
                      "requests_short": window(p_total, n - 1, short_pts) if n else 0.0})
    requests, failed = p_total[-1], p_bad[-1]
    slices = p_slices[-1]
    return {"key": sli["key"], "kind": sli["kind"], "labels": sli["labels"], "objective": target,
            "requests": requests, "bad": failed,
            "sli_occurrences": None if not requests else 1.0 - failed / requests,
            "sli_timeslices": None if not slices else 1.0 - p_slice_bad[-1] / slices,
            "tiers": tiers, "alerts": alerts, "held_by_low_traffic_guard": unguarded}


def evaluate(series: list[dict], start: datetime, step_seconds: int, cfg: dict, method: str | None = None) -> dict:
    """Every SLI over the whole window, with alert start/clear times, scrape gaps and counter resets."""
    method = method or (cfg.get("defaults") or {}).get("budgeting_method", "occurrences")
    if method not in METHODS:
        raise ValueError(f"budgeting method must be one of {METHODS}, got {method!r}")
    counters_cfg = cfg.get("counters") or {}
    min_requests = float(counters_cfg.get("min_requests", 100))
    ladder = cfg.get("burn_rate_ladder") or []

    def at(i: int) -> str:
        return to_utc_iso(start + timedelta(seconds=i * step_seconds))

    n = max((len(s.get("values") or []) for s in series), default=0)
    missing = [any(i < len(s.get("values") or []) and s["values"][i] is None for s in series) for i in range(n)]
    gaps = [{"state": "NO_DATA", "from": at(a), "to": at(b), "points": b - a + 1} for a, b in _runs(missing)]
    resets = [{"at": at(i), "series": {"name": s.get("name"), "labels": s.get("labels") or {}}}
              for s in series if s.get("type", "counter") == "counter"
              for i in increases(s.get("values") or [])[1]]
    results = [_evaluate_one(s, ladder, min_requests, method, step_seconds, at) for s in slis(series, cfg)]
    return {"window": {"start": at(0), "end": at(max(0, n - 1)), "points": n, "step_seconds": step_seconds},
            "settings": {"method": method, "min_requests": min_requests,
                         "latency_threshold_ms": counters_cfg.get("latency_threshold_ms", 300),
                         "latency_objective": counters_cfg.get("latency_objective", 0.99)},
            "no_data": gaps, "resets": resets, "slis": results,
            "firing": [{"sli": r["key"], "tier": t["tier"]} for r in results for t in r["tiers"]
                       if t["state"] == "FIRING"]}
