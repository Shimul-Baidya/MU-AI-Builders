"""R1: the user-visible SLI from raw request rows, with every exclusion counted and explained.

Two independent paths (Appendix A.3): request rows, and the edge's metric series with the
same exclusions applied by label. The view reports whether both paths agree.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.model import MetricSample, RequestObs
from core.slo.exclusions import ExclusionRule


@dataclass(frozen=True)
class ExclusionResult:
    id: str
    enabled: bool
    removed: int  # rows this rule matches, counted independently of the other rules
    sli_without: float | None  # the SLI with only this rule disabled
    explain: str


@dataclass(frozen=True)
class Indicator:
    raw_total: int
    raw_errors: int
    total: int  # user-visible requests (no enabled rule matched)
    errors: int
    exclusions: list[ExclusionResult]

    @property
    def raw_rate(self) -> float:
        return self.raw_errors / self.raw_total if self.raw_total else 0.0

    @property
    def rate(self) -> float:
        return self.errors / self.total if self.total else 0.0

    @property
    def sli(self) -> float:
        return 1.0 - self.rate


def _sli(errors: int, total: int) -> float | None:
    return 1.0 - errors / total if total else None


def compute(requests: list[RequestObs], rules: list[ExclusionRule]) -> Indicator:
    matched = {r.id: [r.matches(q) for q in requests] for r in rules}
    failed = [q.failed for q in requests]
    enabled = [r.id for r in rules if r.enabled]

    def kept_counts(active: list[str]) -> tuple[int, int]:
        errors = total = 0
        for i, f in enumerate(failed):
            if not any(matched[a][i] for a in active):
                total += 1
                errors += f
        return errors, total

    errors, total = kept_counts(enabled)
    results = []
    for r in rules:
        removed = sum(matched[r.id])
        others = [a for a in enabled if a != r.id]
        e_wo, t_wo = kept_counts(others)
        results.append(ExclusionResult(r.id, r.enabled, removed, _sli(e_wo, t_wo), r.explain(removed)))
    return Indicator(len(requests), sum(failed), total, errors, results)


def metric_path(metrics: list[MetricSample], edge: str | None, rules: list[ExclusionRule],
                cfg: dict) -> tuple[float, float] | None:
    """User-visible (errors, total) from the edge's metric series alone.

    cfg (slo.yaml `metric_path`): total / errors metric names and the label naming the edge.
    Rules with a `metric_match` are subtracted by label. Excluded requests that only appear
    as errors (shed 429s carry a status label on the error series only) are also removed
    from the total.
    """
    total_name = cfg.get("total", "http_requests_total")
    errors_name = cfg.get("errors", "http_requests_errors_total")
    edge_label = cfg.get("edge_label", "source")

    def at_edge(name: str) -> list[MetricSample]:
        return [m for m in metrics if m.name == name and (edge is None or m.labels.get(edge_label) == edge)]

    totals, errors = at_edge(total_name), at_edge(errors_name)
    if not totals or not errors:
        return None
    matchers = [r.metric_match for r in rules if r.enabled and r.metric_match]
    breakdown = {k for mm in matchers for k in mm}

    def whole(series: list[MetricSample]) -> float:
        plain = [m.value for m in series if not breakdown & set(m.labels)]
        return sum(plain) if plain else sum(m.value for m in series)

    def part(series: list[MetricSample], mm: dict[str, str]) -> float:
        return sum(m.value for m in series if all(str(m.labels.get(k)) == v for k, v in mm.items()))

    err, tot = whole(errors), whole(totals)
    for mm in matchers:
        removed_errors = part(errors, mm)
        removed_total = part(totals, mm)
        err -= removed_errors
        tot -= removed_total if removed_total else removed_errors
    return err, tot
