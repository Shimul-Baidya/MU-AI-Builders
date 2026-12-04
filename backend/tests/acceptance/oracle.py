"""Reference numbers computed straight from a fixture file: the test oracle, not product code.

It re-derives what the statement says the platform must compute (Section 5 R1, Appendix A,
Appendix C), so the acceptance tests do not rest only on numbers typed into a JSON file.
It reads values, labels and fields and never record IDs, so it works on any --seed.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

Row = dict
Rule = Callable[[Row], bool]

# The three exclusions the statement fixes (Decision 1, R1). IDs match config/slo.yaml.
RULES: dict[str, Rule] = {
    "canary-route": lambda r: bool(r["is_canary"]),
    "mesh-local-rate-limit": lambda r: bool(r["mesh_rejected"]),
    "retried-attempt": lambda r: int(r["attempt_number"]) > 1,
}


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


@cache
def load_cached(path: str) -> dict:
    """Parsed once per session. Callers must not modify the result."""
    return load(Path(path))


def rows(doc: dict) -> list[Row]:
    obs = doc["request_observations"]
    cols = obs["columns"]
    return [dict(zip(cols, r, strict=True)) for r in obs["rows"]]


def _errors(reqs: list[Row]) -> int:
    return sum(1 for r in reqs if r["outcome"] == "error")


@dataclass(frozen=True)
class Measure:
    requests: int
    raw_errors: int
    excluded: dict[str, int]  # rule -> rows that rule matches, counted independently
    errors: int  # user-visible errors (rows no enabled rule matches)
    total: int  # user-visible total
    without: dict[str, tuple[int, int]]  # rule -> (errors, total) with only that rule disabled

    @property
    def rate(self) -> float:
        return self.errors / self.total if self.total else 0.0

    def burn(self, objective: float) -> float:
        return self.rate / (1 - objective)

    def sli_without(self, rule: str) -> float | None:
        errors, total = self.without[rule]
        return 1 - errors / total if total else None


def measure(doc: dict, rules: dict[str, Rule] = RULES) -> Measure:
    reqs = rows(doc)

    def kept(active: list[str]) -> list[Row]:
        return [r for r in reqs if not any(rules[k](r) for k in active)]

    everything = list(rules)
    keep = kept(everything)
    without = {}
    for rule in everything:
        rest = kept([k for k in everything if k != rule])
        without[rule] = (_errors(rest), len(rest))
    return Measure(
        requests=len(reqs),
        raw_errors=_errors(reqs),
        excluded={k: sum(1 for r in reqs if f(r)) for k, f in rules.items()},
        errors=_errors(keep),
        total=len(keep),
        without=without,
    )


@cache
def measure_cached(path: str) -> Measure:
    return measure(load_cached(path))


# ---- time ---------------------------------------------------------------------------------

def ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def window_seconds(doc: dict) -> float:
    w = doc["window"]
    return (ts(w["end"]) - ts(w["start"])).total_seconds()


def decision_time(doc: dict) -> datetime:
    """The scenario clock: context.decision_time if declared, else the end of the window."""
    declared = doc.get("context", {}).get("decision_time")
    return ts(declared) if declared else ts(doc["window"]["end"])


UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def duration(text: str) -> float:
    """'5m' -> 300.0, '1h' -> 3600.0, '3d' -> 259200.0."""
    return float(text[:-1]) * UNITS[text[-1]]


def window_label(doc: dict) -> str:
    return f"{round(window_seconds(doc) / 60)}m"


def burn_over(doc: dict, m: Measure, objective: float, span_s: float) -> float:
    """Burn over a window of span_s seconds that ends at the fixture's end.

    A window no longer than the fixture sees the fixture's rate. A longer one is the fixture
    plus a clean prior at the same request rate and no errors (the Section 17 / errata #5
    reading of a 5-minute fixture).
    """
    w = window_seconds(doc)
    if span_s <= w:
        return m.burn(objective)
    return m.errors / (m.total * span_s / w) / (1 - objective)


def expected_tier(doc: dict, m: Measure, objective: float, reading: str,
                  long: str, short: str, factor: float) -> dict:
    """What one ladder tier must show (MASTER_PLAN 5.1, Appendix C, Section 17).

    part1      the short window must fit inside the fixture; the long window is the short
               rate extrapolated ("if the rate held"). Otherwise INSUFFICIENT_DATA.
    corrected  long and short windows with a clean prior; while the short window burns at or
               above the factor but the long one has not caught up, projected_fire_at is when
               it will, if the rate holds from the window start.
    """
    w, long_s, short_s = window_seconds(doc), duration(long), duration(short)
    if reading == "part1":
        if short_s > w:
            return {"burn_long": None, "burn_short": None, "state": "INSUFFICIENT_DATA",
                    "projected_fire_at": None}
        b = m.burn(objective)
        return {"burn_long": b, "burn_short": b, "state": "FIRING" if b >= factor else "NOT_FIRING",
                "projected_fire_at": None}
    b_long = burn_over(doc, m, objective, long_s)
    b_short = burn_over(doc, m, objective, short_s)
    firing = b_long >= factor and b_short >= factor
    projected = None
    if not firing and b_short >= factor and m.errors:
        needed = factor * (1 - objective) * m.total * long_s / w  # errors in the long window
        seconds = needed / (m.errors / w)
        projected = (ts(doc["window"]["start"]) + timedelta(seconds=seconds)).isoformat()
    return {"burn_long": b_long, "burn_short": b_short,
            "state": "FIRING" if firing else "NOT_FIRING", "projected_fire_at": projected}


AMPLIFICATION_KEYS = ("internal_error_rate", "amplification_factor", "failed_attempt_rate",
                      "attempts_per_failed_request", "load_amplification")


def amplification(m: Measure) -> dict[str, float]:
    """Retry amplification, both readings (case D: Part I and Section 17 item 8)."""
    return {
        # Part I: internal (attempt-level) error rate against the user-visible one
        "internal_error_rate": m.raw_errors / m.total,
        "amplification_factor": (m.raw_errors / m.total) / m.rate if m.rate else 0.0,
        # Section 17: failed attempts over all attempts, attempts behind each failed
        # request (every retry failed: upstream_rq_retry_success is 0), load added
        "failed_attempt_rate": m.raw_errors / m.requests,
        "attempts_per_failed_request": m.raw_errors / m.errors if m.errors else 0.0,
        "load_amplification": m.requests / m.total,
    }


# ---- metric path (Appendix A.3: the same answers from metric_series labels) ----------------

def series(doc: dict, name: str) -> list[tuple[dict, float]]:
    return [(s.get("labels", {}), s["value"]) for s in doc.get("metric_series", [])
            if s.get("name") == name]


def value(doc: dict, name: str, **labels: str) -> float | None:
    """Sum of the series called `name` whose labels include `labels`; None if none match."""
    hits = [v for lab, v in series(doc, name)
            if all(str(lab.get(k)) == str(want) for k, want in labels.items())]
    return sum(hits) if hits else None


def counter(doc: dict, short_name: str) -> float | None:
    """An Envoy counter by short name (upstream_rq_retry -> envoy_cluster_upstream_rq_retry)."""
    for name in (short_name, f"envoy_cluster_{short_name}", f"envoy_{short_name}"):
        found = value(doc, name)
        if found is not None:
            return found
    return None


def edge_service(doc: dict) -> str | None:
    path = doc.get("context", {}).get("edge_path") or [None]
    return path[0] if isinstance(path[0], str) else None


def metric_path(doc: dict) -> tuple[float, float] | None:
    """User-visible (errors, total) from the edge's metric series alone (Appendix A.3).

    Edge requests minus the canary-labelled ones (rollout=canary) and the shed ones
    (status=429). Retried attempts never reach the edge counter, so nothing to subtract.
    """
    edge = edge_service(doc)

    def at_edge(name: str) -> list[tuple[dict, float]]:
        return [(lab, v) for lab, v in series(doc, name)
                if edge is None or lab.get("source") == edge]

    def whole(s: list[tuple[dict, float]]) -> float:
        plain = [v for lab, v in s if "rollout" not in lab and "status" not in lab]
        return sum(plain) if plain else sum(v for _, v in s)

    def part(s: list[tuple[dict, float]], label: str, want: str) -> float:
        return sum(v for lab, v in s if str(lab.get(label)) == want)

    totals, errors = at_edge("http_requests_total"), at_edge("http_requests_errors_total")
    if not totals or not errors:
        return None
    shed = part(errors, "status", "429")
    return (whole(errors) - part(errors, "rollout", "canary") - shed,
            whole(totals) - part(totals, "rollout", "canary") - shed)


# ---- config revisions and context ------------------------------------------------------------

def revisions(doc: dict) -> list[dict]:
    return list(doc.get("config_revisions", []))


def object_ref(rev: dict) -> str:
    return f'{rev["object_kind"]}/{rev["object_name"]}'


def latest_change(doc: dict, ref: str | None = None) -> dict | None:
    """Most recent config revision (optionally for one object) committed before decision time."""
    cutoff = decision_time(doc)
    revs = [r for r in revisions(doc)
            if (ref is None or object_ref(r) == ref) and ts(r["committed_at"]) <= cutoff]
    return max(revs, key=lambda r: ts(r["committed_at"])) if revs else None


def age_minutes(doc: dict, rev: dict) -> float:
    return (decision_time(doc) - ts(rev["committed_at"])).total_seconds() / 60


def crashed_pods(doc: dict) -> list[str]:
    return [lab["pod"] for lab, v in series(doc, "kube_pod_status_ready")
            if v == 0 and "pod" in lab]


def self_heal_controllers(doc: dict) -> list[dict]:
    return [c for c in doc.get("context", {}).get("controllers", []) if c.get("self_heal")]


def active_canary_routes(doc: dict) -> list[dict]:
    return list(doc.get("context", {}).get("active_canary_routes", []))
