"""The chain as Pipes and Filters: Observe -> Correlate/Attribute -> Decide (blast, severity, plan).

`run` is deterministic for a bundle + config + reading, so the incident view can be recomputed
from stored observations whenever the configuration changes (R1: no re-ingest). Lifecycle
status and history come from the event store, not from this function.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core import attribution as attr_mod
from core import blast as blast_mod
from core import classify, ladder, lifecycle
from core.model import Bundle
from core.ports import Reasoning
from core.safety import SafetyContext, run_chain
from core.slo import budget as budget_mod
from core.slo import burn, indicator, latency
from core.slo.exclusions import rules_from_config
from core.timeutil import label_minutes, parse_ts, to_bst_iso

MECHANISM_TEXT = {
    "upstream_overflow": "upstream connection-pool overflow (Envoy UO, refused by the caller's sidecar)",
    "rate_limited": "requests shed by the edge's local rate limiter (429 RL)",
    "canary_regression": "a failing canary subset",
    "pod_crashloop": "a single replica in CrashLoopBackOff",
    "invalid_value_applied": "an invalid configuration value applied by the earlier remediation",
    "retry_amplification": "retries amplifying upstream failures",
    "upstream_change": "a change to the failing upstream outside the mesh config (its own 503s, both reporters)",
    "app_regression": "an application deploy returning errors",
    "metastable": "a metastable retry storm: the cause was reverted, the upstream stays saturated",
    "operator_precedent": "the cause an operator named for the same failure earlier (reused correction)",
}


@dataclass
class Result:
    view: dict[str, Any]
    events: list[tuple[str, dict]]  # (type, payload) in order; payload may carry "status"
    plan: Any = None  # core.ladder.Plan with the safety chain applied, for the command handlers
    attribution: Any = None
    signals: list = field(default_factory=list)


def args_hash(args: dict) -> str:
    """sha256 of the canonical JSON of an action's arguments: an approval binds to these exact bytes."""
    return hashlib.sha256(json.dumps(args, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def objective_for(slo: dict, service: str | None) -> tuple[float, float]:
    d = slo.get("defaults", {})
    o = (slo.get("services") or {}).get(service or "", {}) or {}
    return float(o.get("objective", d.get("objective", 0.999))), float(o.get("window_days", d.get("window_days", 30)))


def _query(rec: Any, kind: str) -> str:
    if kind == "metric":
        labels = ",".join(f'{k}="{v}"' for k, v in sorted(rec.labels.items()))
        return f"sum({rec.name}{{{labels}}})"
    if kind == "log":
        return f'{{service="{rec.service}"}} | json | id="{rec.id}"'
    if kind == "span":
        return f'{{ trace:id = "{rec.trace_id}" && span:id = "{rec.span_id}" }}'
    return f"git show {rec.commit_sha} -- {rec.path}" if getattr(rec, "commit_sha", None) else f"change {rec.id}"


def evidence_store(bundle: Bundle) -> dict[str, dict]:
    store: dict[str, dict] = {}
    for m in bundle.metrics:
        store[m.id] = {"kind": "metric", "query": _query(m, "metric"), "value": m.value, "adapter": "fixtures",
                       "raw": {"name": m.name, "labels": m.labels}}
    for lg in bundle.logs:
        store[lg.id] = {"kind": "log", "query": _query(lg, "log"), "value": lg.message, "adapter": "fixtures",
                        "untrusted": True, "raw": {"service": lg.service, "level": lg.level,
                                                   "timestamp": to_bst_iso(lg.ts), "trace_id": lg.trace_id}}
    for s in bundle.spans:
        store[s.id] = {"kind": "span", "query": _query(s, "span"), "value": s.status_code, "adapter": "fixtures",
                       "raw": {"service": s.service, "span_kind": s.span_kind, "attributes": s.attributes,
                               "parent_span_id": s.parent_span_id}}
    for c in bundle.changes:
        store[c.id] = {"kind": "change", "query": _query(c, "change"),
                       "value": f"{c.previous_value} -> {c.current_value}", "adapter": "fixtures", "untrusted": True,
                       "raw": {"object": c.object_ref, "field": c.field, "author": c.author, "message": c.message,
                               "committed_at": to_bst_iso(c.committed_at), "source": c.source}}
    return store


def _change_view(ch) -> dict:
    if not ch:
        return {"source": "none", "note": "observed state, not a recorded change"}
    return {"source": ch.source, "id": ch.id, "sha": ch.commit_sha, "author": ch.author, "merged_by": ch.merged_by,
            "committed_at": to_bst_iso(ch.committed_at), "merged_at": to_bst_iso(ch.merged_at),
            "synced_at": to_bst_iso(ch.synced_at), "message": ch.message, "repository": ch.repository}


def tiers_view(tiers: list) -> list[dict]:
    return [{"tier": t.tier, "long": t.long, "short": t.short, "factor": t.factor, "action": t.action,
             "burn_long": t.burn_long, "burn_short": t.burn_short, "state": t.state,
             "projected_fire_at": to_bst_iso(t.projected_fire_at), "assumption": t.assumption} for t in tiers]


def latency_of(bundle: Bundle, slo: dict, service: str | None, reading: str):
    """R8 latency SLI from the bundle's histograms; threshold, objective and guard come from config."""
    if not bundle.histograms:
        return None
    cnt = slo.get("counters") or {}
    if cnt.get("latency_threshold_ms") is None or cnt.get("latency_objective") is None:
        return latency.LatencyResult(0.0, 0.0, service, 0.0, 0.0, [], [], missing=(
            "set counters.latency_threshold_ms and counters.latency_objective in config/slo.yaml"))
    return latency.evaluate(bundle.histograms, service=service, threshold_ms=float(cnt["latency_threshold_ms"]),
                            objective=float(cnt["latency_objective"]), ladder=slo.get("burn_rate_ladder", []),
                            min_requests=float(cnt.get("min_requests", 0)), window_start=bundle.window_start,
                            window_seconds=bundle.window_seconds, reading=reading)


def latency_view(lat) -> dict | None:
    if lat is None:
        return None
    return {"service": lat.service, "threshold_ms": lat.threshold_ms, "objective": lat.objective,
            "good_bucket": f"le={lat.threshold_ms:g}" if lat.threshold_ms else None,
            "decision_window": {"good": lat.good, "total": lat.total, "sli": lat.sli},
            "baseline": lat.baseline, "routes": lat.routes, "missing": lat.missing,
            "ladder": [{**row, "measured_burn_long": (lat.measured or {}).get(row["tier"], {}).get("burn_long"),
                        "measured_burn_short": (lat.measured or {}).get(row["tier"], {}).get("burn_short")}
                       for row in tiers_view(lat.ladder)]}


def _guard_view(g) -> dict:
    return {"guard": g.guard, "result": g.result, "reason": g.reason, "approver_role": g.approver_role}


def run(bundle: Bundle, slo: dict, agent: dict, reading: str, reasoner: Reasoning,
        decision_time: datetime | None = None, approvals: dict[str, str] | None = None,
        edits: dict[str, dict] | None = None, precedents: list[dict] | None = None) -> Result:
    """approvals: action id -> the args hash a human approved (from the event store).
    edits: action id -> the arguments a human set by editing the plan (a correction); the guards and the
    args hash then judge the edited action, so an approval of the old arguments no longer counts."""
    # The environment may state when the decision is taken (scenario F); else the window's end.
    decision_time = decision_time or parse_ts(bundle.context.get("decision_time")) or bundle.window_end
    rules = rules_from_config(slo.get("exclusions", []))
    service = max({q.service for q in bundle.requests}, key=[q.service for q in bundle.requests].count) \
        if bundle.requests else None
    objective, window_days = objective_for(slo, service)
    metric_cfg = slo.get("metric_path", {}) or {}

    # Observe (R1)
    ind = indicator.compute(bundle.requests, rules)
    mp = indicator.metric_path(bundle.metrics, bundle.edge_service, rules, metric_cfg)
    agrees = bool(mp) and round(mp[0]) == ind.errors and round(mp[1]) == ind.total
    bud = budget_mod.compute(objective, bundle.requests_per_second, window_days, ind.errors)
    tiers = burn.evaluate(slo.get("burn_rate_ladder", []), ind.errors, ind.total, bundle.window_start,
                          bundle.window_seconds, objective, reading)
    single = burn.burn_factor(ind.rate, objective)
    lat = latency_of(bundle, slo, service, reading)

    # Correlate + Attribute (R2)
    sigs = classify.signals(bundle)
    att = attr_mod.attribute(bundle, sigs, reading, metric_cfg, precedents)

    # Decide (R3, R4)
    bl = blast_mod.compute(bundle, rules, att, reading, ind.rate, ind.errors)
    shed = next((e.removed for e in ind.exclusions
                 for r in rules if r.id == e.id and r.metric_match and "status" in r.metric_match), 0)
    sev, sev_reason = blast_mod.severity(tiers, att, bundle, decision_time, single, shed, reading,
                                         float((slo.get("severity") or {}).get("projected_page_horizon_minutes", 15)),
                                         latency=lat)
    autonomy = agent.get("autonomy", {}) or {}
    plan = ladder.build(att, autonomy.get("per_action", {}) or {})
    if plan:
        for a in plan.actions:
            if a.id in (edits or {}):
                a.args = {**a.args, **{k: v for k, v in edits[a.id].items() if k in a.args}}
        approved = frozenset(a.id for a in plan.actions if (approvals or {}).get(a.id) == args_hash(a.args))
        ctx = SafetyContext(bundle, decision_time, slo.get("safety", {}) or {}, autonomy, approved)
        for a in plan.actions:
            run_chain(a, ctx)

    # Explain (Reasoning port: advisory only)
    chosen = att.chosen
    facts = {
        "service": service, "user_visible_rate": ind.rate, "burn": single, "severity": sev,
        "mechanism": chosen.mechanism if chosen else None,
        "mechanism_text": MECHANISM_TEXT.get(chosen.mechanism, chosen.mechanism) if chosen else None,
        "object": chosen.object if chosen else None, "field": chosen.field if chosen else None,
        "old": chosen.old if chosen else None, "new": chosen.new if chosen else None,
        "change": _change_view(chosen.change) if chosen and chosen.change else None,
        "decision_time": to_bst_iso(decision_time),
        "distinguishing_metric": att.distinguishing_metric, "unknowns": list(att.unknowns),
        "missing_evidence": list(att.missing_evidence),
        "emergency_pattern": bundle.context.get("declared_emergency_pattern")
        or (slo.get("safety") or {}).get("emergency_pattern"),
        "co_changed": [{"field": c.field, "old": c.old, "new": c.new} for c in att.candidates
                       if c.verdict == "co-changed"],
    }
    ai = reasoner.explain(facts)

    # Lifecycle walk (validated transition by transition) and the events that record it.
    events: list[tuple[str, dict]] = []
    status: str | None = None

    def move(target: str, type_: str, payload: dict) -> None:
        nonlocal status
        status = lifecycle.transition(status, target)
        events.append((type_, {**payload, "status": status}))

    title = (f"{service}: {MECHANISM_TEXT.get(chosen.mechanism, chosen.mechanism)} on {chosen.object}"
             if chosen else f"{service}: user-visible errors, cause under review")
    move("DETECTED", "incident_detected", {"title": title, "scenario": bundle.scenario, "reading": reading,
                                           "decision_time": to_bst_iso(decision_time)})
    events.append(("indicator_computed", {"objective": objective, "user_visible_rate": ind.rate,
                                          "burn_single_window": single, "metric_path_agrees": agrees,
                                          "latency_sli": lat.sli if lat else None,
                                          "latency_firing_tiers": [x.tier for x in lat.firing] if lat else []}))
    events.append(("severity_changed", {"level": sev, "reason": sev_reason}))
    move("ATTRIBUTING", "attribution_started", {"signals": len(sigs)})
    if att.state == "ATTRIBUTED" and chosen:
        move("ATTRIBUTED", "cause_attributed", {"candidate_id": chosen.id, "object": chosen.object,
                                                "field": chosen.field, "old": chosen.old, "new": chosen.new,
                                                "evidence": chosen.evidence, "adapter": ai.get("adapter")})
        if plan:
            move("PLANNING", "plan_proposed", {"plan_id": plan.id, "actions": [a.action for a in plan.actions]})
            first = plan.actions[0]
            refused = [a for a in plan.actions if a.state == "REFUSED"]
            for a in refused:
                g = next(g for g in a.safety if g.result == "REFUSE")
                events.append(("action_refused", {"action_id": a.id, "action": a.action, "guard": g.guard,
                                                  "reason": g.reason}))
            if chosen.mechanism == "invalid_value_applied":
                move("ESCALATED", "incident_escalated",
                     {"reason": "the earlier remediation failed (max_remediation_attempts reached); a human owns "
                                "this now", "evidence": chosen.evidence})
            elif first.state == "REFUSED":
                g = next(g for g in first.safety if g.result == "REFUSE")
                move("ESCALATED", "incident_escalated", {"reason": f"{g.guard}: {g.reason}"})
            elif any(a.state == "HELD" for a in plan.actions):
                held = [a for a in plan.actions if a.state == "HELD"]
                move("AWAITING_APPROVAL", "approval_requested",
                     {"actions": [{"action_id": a.id, "action": a.action,
                                   "holds": [_guard_view(g) for g in a.safety if g.result == "HOLD"]} for a in held]})
    else:
        move("NEEDS_REVIEW", "cause_declined", {"missing_evidence": att.missing_evidence, "question": att.question})

    ladder_view = tiers_view(tiers)
    view = {
        "title": title,
        "status": status,
        "severity": {"level": sev, "reason": sev_reason},
        "reading": reading,
        "scenario": bundle.scenario,
        "decision_time": to_bst_iso(decision_time),
        "indicator": {
            "service": service, "measured_at": bundle.edge_service, "objective": objective,
            "window_days": window_days,
            "raw": {"total": ind.raw_total, "errors": ind.raw_errors, "rate": ind.raw_rate},
            "exclusions": [{"id": e.id, "enabled": e.enabled, "removed": e.removed, "sli_without": e.sli_without,
                            "explain": e.explain} for e in ind.exclusions],
            "user_visible": {"total": ind.total, "errors": ind.errors, "rate": ind.rate, "sli": ind.sli},
            "metric_path_agrees": agrees,
            "metric_path": {"errors": mp[0], "total": mp[1]} if mp else None,
            "budget": {"allowed_failures": bud.allowed_failures, "consumed_failures": bud.consumed_failures,
                       "consumed_pct": bud.consumed_pct, "remaining_pct": bud.remaining_pct},
            "ladder": ladder_view,
            "single_window": {"window": label_minutes(bundle.window_seconds), "burn": single},
            "latency": latency_view(lat),
        },
        "candidates": [{"id": c.id, "object": c.object, "field": c.field, "old": c.old, "new": c.new,
                        "change": _change_view(c.change), "mechanism": c.mechanism, "checks": c.checks,
                        "evidence": c.evidence, "verdict": c.verdict, "why": c.why} for c in att.candidates],
        "ruled_out": att.ruled_out,
        "attribution": {
            "state": att.state, "candidate_id": chosen.id if chosen else None,
            "distinguishing_metric": att.distinguishing_metric, "ai": ai,
            "human": {"decision": None}, "missing_evidence": att.missing_evidence, "question": att.question,
            "sources_searched": att.sources_searched, "precedents": att.precedents, "unknowns": att.unknowns,
            "suspects": att.suspects,
        },
        "evidence": evidence_store(bundle),
        "blast": {"services": bl.services, "routes": bl.routes, "pods": bl.pods, "internal_rate": bl.internal_rate,
                  "user_visible_rate": bl.user_visible_rate, "amplification": bl.amplification,
                  "load_amplification": bl.load_amplification, "counters": bl.counters},
        "plan": None if not plan else {
            "id": plan.id,
            "actions": [{"id": a.id, "ladder_level": a.ladder_level, "action": a.action, "target": a.target,
                         "args": a.args, "args_hash": args_hash(a.args), "idempotency": a.idempotency,
                         "reversible": a.reversible,
                         "blast_radius": a.blast_radius, "channel": a.channel,
                         "autonomy_required": a.autonomy_required,
                         "safety": [_guard_view(g) for g in a.safety], "state": a.state,
                         "edited": a.id in (edits or {})} for a in plan.actions],
            "rejected": plan.rejected,
        },
        "saga": [],
        "verification": {**(att.verification or {"cause_removed": None, "symptom_resolved": None}), "series": []},
        "agent": {"autonomy": "L0" if autonomy.get("kill_switch") else autonomy.get("default", "L1"),
                  "kill_switch": bool(autonomy.get("kill_switch")), "steps": 0, "last_guardrail": "none"},
    }
    return Result(view, events, plan, att, sigs)
