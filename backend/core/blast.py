"""R3: blast radius, internal vs user-visible error rate, retry amplification, and severity.

Severity comes from measured impact and the burn ladder, never from how many errors were
logged (Section 3): SEV-1 a tier fires (or is projected to fire soon) on the edge SLI;
SEV-2 degradation confined to a canary, a pod, shedding, or a burn below the page threshold;
SEV-3 an anomaly with no user-visible impact; UNATTRIBUTED when the cause cannot be claimed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from core.attribution import Attribution
from core.model import Bundle
from core.slo.burn import TierResult
from core.slo.exclusions import ExclusionRule
from core.timeutil import label_minutes, to_bst_iso


@dataclass(frozen=True)
class Blast:
    services: list[str]
    routes: list[str]
    pods: list[str]
    internal_rate: float | None
    user_visible_rate: float | None
    amplification: float | None
    load_amplification: float | None
    counters: dict[str, float]


def compute(bundle: Bundle, rules: list[ExclusionRule], attribution: Attribution, reading: str,
            user_visible_rate: float, user_visible_errors: int) -> Blast:
    enabled = [r for r in rules if r.enabled]
    kept_failed = [q for q in bundle.requests if q.failed and not any(r.matches(q) for r in enabled)]
    routes = sorted({q.route for q in kept_failed})
    edge = [bundle.edge_service] if bundle.edge_service else []
    services = edge + sorted({q.service for q in kept_failed} - set(edge))
    chosen = attribution.chosen
    pods = [chosen.object.split("/", 1)[1]] if chosen and chosen.mechanism == "pod_crashloop" else []

    # Amplification works on attempts: canary and shed requests are a different population.
    base = [q for q in bundle.requests if not q.is_canary and not q.mesh_rejected]
    first = [q for q in base if q.attempt_number <= 1]
    retried = [q for q in base if q.attempt_number > 1]
    failed_attempts = sum(q.failed for q in base)
    counters = {m.name: m.value for m in bundle.metrics
                if m.name in ("envoy_cluster_upstream_rq_total", "envoy_cluster_upstream_rq_retry",
                              "envoy_cluster_upstream_rq_retry_success")}
    if not retried or not first:
        return Blast(services, routes, pods, user_visible_rate, user_visible_rate, None, None, counters)
    load = len(base) / len(first)
    if reading == "part1":  # Part I: internal (per request) 12 % / user-visible 4 % = 3
        internal = failed_attempts / len(first)
        amp = internal / user_visible_rate if user_visible_rate else None
    else:  # Section 17 item 4: failed attempts / attempts; attempts per failed request
        internal = failed_attempts / len(base)
        amp = failed_attempts / user_visible_errors if user_visible_errors else None
    return Blast(services, routes, pods, internal, user_visible_rate, amp, load, counters)


def _measured_note(latency, t: TierResult) -> str:
    m = (latency.measured or {}).get(t.tier)
    if not m or t.burn_long is None or m["burn_long"] >= t.factor:
        return ""
    return (f". Assumption: the {t.short} burn is carried into the {t.long} window (reading part1); measured over "
            f"the real {t.long} it is {m['burn_long']:.1f}x, so on the 72 h data this tier has not paged yet")


def severity(ladder: list[TierResult], attribution: Attribution, bundle: Bundle, decision_time: datetime,
             single_window_burn: float, shed: int, reading: str, horizon_minutes: float,
             latency=None) -> tuple[str, str]:
    firing = [t for t in ladder if t.state == "FIRING"]
    if firing:
        t = firing[0]
        return "SEV-1", (f"tier {t.tier} firing: long {t.burn_long:.1f}x / short {t.burn_short:.1f}x >= "
                         f"{t.factor:g} ({t.long}/{t.short}, reading: {reading})")
    slow = latency.firing if latency is not None else []
    if slow:
        t = slow[0]
        share = (1 - latency.sli) if latency.sli is not None else 0.0
        return "SEV-1", (f"latency SLI tier {t.tier} firing: long {t.burn_long:.1f}x / short {t.burn_short:.1f}x >= "
                         f"{t.factor:g} ({t.long}/{t.short}); {share:.1%} of requests slower than "
                         f"{latency.threshold_ms:g} ms in the last {label_minutes(bundle.window_seconds)}; "
                         "availability is not paging" + _measured_note(latency, t))
    soon = [t for t in ladder if t.projected_fire_at
            and t.projected_fire_at - decision_time <= timedelta(minutes=horizon_minutes)]
    if soon:
        t = soon[0]
        return "SEV-1", (f"tier {t.tier} projected to page at {to_bst_iso(t.projected_fire_at)} "
                         f"(short {t.burn_short:.1f}x >= {t.factor:g}; long {t.burn_long:.1f}x catching up, "
                         f"reading: {reading})")
    chosen = attribution.chosen
    if chosen and chosen.mechanism == "canary_regression":
        return "SEV-2", f"confined to the canary ({chosen.object}); user-visible burn {single_window_burn:.1f}x"
    if chosen and chosen.mechanism == "pod_crashloop":
        return "SEV-2", f"confined to one replica ({chosen.object}); user-visible burn {single_window_burn:.2f}x"
    if shed:
        return "SEV-2", (f"edge limiter shed {shed:,} requests (excluded); user-visible burn "
                         f"{single_window_burn:.1f}x below every page threshold")
    later = [t for t in ladder if t.projected_fire_at]
    if later and single_window_burn >= 1:
        t = later[0]
        return "SEV-2", (f"user-visible burn {single_window_burn:.1f}x; tier {t.tier} projected to page at "
                         f"{to_bst_iso(t.projected_fire_at)} (short {t.burn_short:.1f}x >= {t.factor:g}, long "
                         f"{t.burn_long:.1f}x catching up), beyond the {horizon_minutes:g}-minute paging horizon")
    if single_window_burn >= 1:
        return "SEV-2", f"user-visible burn {single_window_burn:.1f}x, below every page threshold"
    if attribution.state != "ATTRIBUTED":
        return "UNATTRIBUTED", "anomaly detected; the evidence does not support a specific cause"
    return "SEV-3", f"no measured user-visible impact (burn {single_window_burn:.2f}x)"
