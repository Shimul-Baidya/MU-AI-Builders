"""R2/R10: attribute a failure to an object, field, old -> new value and change event, by mechanism.

Each failure mechanism names which configuration fields can produce it (the catalogue below,
taken from Appendix B and Section 17). A change becomes a candidate only if it touches such a
field on the exact object the evidence points at. Gating checks: mechanism, direction (the
change moved the value the way that produces the failure) and binding (the limit is actually
being hit). Timing (before_onset) supports but does not gate, because the Part I fixtures
contradict their own commit times (Section 17 item 10); a contradiction is reported as an
unknown. Recency only breaks ties: we attribute by mechanism, not by "the latest commit".

When nothing passes, the platform declines (NEEDS_REVIEW) and lists what is missing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from core.classify import Signal
from core.model import Bundle, ChangeEvent
from core.timeutil import parse_ts

# mechanism -> (field patterns with a stage: earlier stage = closer to the root resource)
POOL_FIELDS: tuple[tuple[str, int], ...] = (
    ("connectionPool.tcp.maxConnections", 1),
    ("connectionPool.http.http1MaxPendingRequests", 2),
    ("connectionPool.http.http2MaxRequests", 2),
    ("connectionPool.http.maxRequestsPerConnection", 3),
)
RATE_LIMIT_HINTS = ("token_bucket", "rate_limit", "ratelimit")
RETRY_HINTS = ("retries.attempts",)
OVERFLOW_SIGNAL = {  # which counter distinguishes a pool overflow, per reading
    "part1": ("envoy_cluster_upstream_cx_overflow", "envoy_cluster_upstream_rq_pending_overflow"),
    "corrected": ("envoy_cluster_upstream_rq_pending_overflow", "envoy_cluster_upstream_cx_overflow"),
}
FAILURE_MODES = {"upstream_overflow", "no_healthy_upstream", "upstream_timeout", "rate_limited",
                 "retry_exhausted", "upstream_error", "upstream_connection_termination",
                 "pod_crashloop", "service_crash", "canary_errors", "pod_not_ready", "service_down"}


@dataclass
class Candidate:
    id: str
    object: str
    field: str
    old: str | None
    new: str | None
    change: ChangeEvent | None
    mechanism: str
    checks: dict[str, bool]
    evidence: list[str]
    stage: int = 1
    verdict: str = "candidate"  # chosen | co-changed | contributing | candidate | ruled_out
    why: str = ""

    @property
    def valid(self) -> bool:
        c = self.checks
        return c["mechanism"] and c["direction"] and c["binding"]


@dataclass
class Attribution:
    state: str  # ATTRIBUTED | NEEDS_REVIEW
    candidates: list[Candidate]
    chosen: Candidate | None
    ruled_out: list[dict]
    distinguishing_metric: str | None
    missing_evidence: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    question: str | None = None
    onset: datetime | None = None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _effective(ch: ChangeEvent) -> datetime | None:
    """When the change reached the cluster: sync, else merge, else commit."""
    return ch.synced_at or ch.merged_at or ch.committed_at


def _pool_stage(field_name: str) -> int | None:
    for pattern, stage in POOL_FIELDS:
        if field_name.endswith(pattern):
            return stage
    return None


def _evidence_for(sigs: list[Signal], bundle: Bundle, ch: ChangeEvent | None, extra_ids=()) -> list[str]:
    ids = [s.evidence_id for s in sigs]
    if ch:
        ids += [s.id for s in bundle.logs if s.fields.get("resource") == ch.object_ref]
        ids.append(ch.id)
    ids += list(extra_ids)
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def _symptom_metrics(bundle: Bundle, metric_cfg: dict) -> list[str]:
    """The edge error counter: every cause claim is about these failures."""
    name = metric_cfg.get("errors", "http_requests_errors_total")
    label = metric_cfg.get("edge_label", "source")
    return [m.id for m in bundle.metrics if m.name == name and m.labels.get(label) == bundle.edge_service
            and not ({"rollout", "status"} & set(m.labels))]


def attribute(bundle: Bundle, sigs: list[Signal], reading: str, metric_cfg: dict) -> Attribution:
    failed = [r.ts for r in bundle.requests if r.failed]
    onset = min(failed) if failed else bundle.window_start
    symptom = _symptom_metrics(bundle, metric_cfg)
    cands: list[Candidate] = []
    used: set[str] = set()

    def before_onset(ch: ChangeEvent | None) -> bool:
        eff = _effective(ch) if ch else None
        return eff is None or eff <= onset

    def add(obj, fld, old, new, ch, mech, checks, sigs_for, stage=1, extra=()):
        cands.append(Candidate(f"cand-{len(cands) + 1}", obj, fld, old, new, ch, mech, checks,
                               _evidence_for(sigs_for, bundle, ch, list(symptom) + list(extra)), stage))
        if ch:
            used.add(ch.id)

    # 1. Pool overflow on an exact upstream host -> that host's DestinationRule pool limits.
    overflow_hosts = {s.upstream for s in sigs if s.mode == "upstream_overflow" and s.upstream}
    for host in sorted(overflow_hosts):
        host_sigs = [s for s in sigs if s.mode == "upstream_overflow" and s.upstream == host]
        for ch in bundle.changes:
            stage = _pool_stage(ch.field)
            if ch.object_kind != "DestinationRule" or ch.object_name != host or stage is None:
                continue
            old, new = _num(ch.previous_value), _num(ch.current_value)
            add(ch.object_ref, ch.field, ch.previous_value, ch.current_value, ch, "upstream_overflow",
                {"mechanism": True, "direction": old is not None and new is not None and new < old,
                 "before_onset": before_onset(ch), "binding": bool(host_sigs)}, host_sigs, stage)

    # 2. Local rate limiting (429 RL) -> the limiter's token bucket.
    rl_sigs = [s for s in sigs if s.mode == "rate_limited"]
    if rl_sigs:
        for ch in bundle.changes:
            if not any(h in ch.field.lower() or h in ch.object_name.lower() for h in RATE_LIMIT_HINTS):
                continue
            old, new = _num(ch.previous_value), _num(ch.current_value)
            add(ch.object_ref, ch.field, ch.previous_value, ch.current_value, ch, "rate_limited",
                {"mechanism": True, "direction": old is not None and new is not None and new < old,
                 "before_onset": before_onset(ch), "binding": True}, rl_sigs)

    # 3. Retries: they amplify failures, they never originate them -> at most "contributing".
    retry_sigs = [s for s in sigs if s.mode in ("retry_amplification", "retry_exhausted")]
    if retry_sigs:
        for ch in bundle.changes:
            if not any(h in ch.field for h in RETRY_HINTS):
                continue
            old, new = _num(ch.previous_value), _num(ch.current_value)
            add(ch.object_ref, ch.field, ch.previous_value, ch.current_value, ch, "retry_amplification",
                {"mechanism": True, "direction": old is not None and new is not None and new > old,
                 "before_onset": before_onset(ch), "binding": True}, retry_sigs)

    # 4. An active canary whose own subset fails -> the canary rollout, not the service.
    routes = bundle.context.get("active_canary_routes") or []
    subsets = {r.get("subset") for r in routes if r.get("subset")}
    canary_sigs = [s for s in sigs if s.subset in subsets and s.mode in FAILURE_MODES]
    if canary_sigs:
        found = False
        for ch in bundle.changes:
            if any(sub in ch.object_name or sub in ch.field for sub in subsets):
                found = True
                add(ch.object_ref, ch.field, ch.previous_value, ch.current_value, ch, "canary_regression",
                    {"mechanism": True, "direction": ch.previous_value != ch.current_value,
                     "before_onset": before_onset(ch), "binding": True}, canary_sigs)
        if not found:
            for r in routes:
                add(r["route"], f"subset {r.get('subset')} weight", None, str(r.get("weight_percent")), None,
                    "canary_regression", {"mechanism": True, "direction": True, "before_onset": True,
                                          "binding": True}, canary_sigs)

    # 5. A single crashed replica -> that pod (no configuration change involved).
    for m in bundle.metrics:
        if m.name == "kube_pod_status_ready" and m.value == 0 and m.labels.get("pod"):
            pod = m.labels["pod"]
            pod_sigs = [s for s in sigs if s.pod == pod]
            crash = any(s.mode == "pod_crashloop" for s in pod_sigs)
            add(f"Pod/{pod}", "status.ready", "true", "false", None, "pod_crashloop",
                {"mechanism": crash, "direction": True, "before_onset": True, "binding": True},
                pod_sigs, extra=[m.id])

    # 6. The platform's own earlier remediation (context.remediation_attempt) as a change source.
    attempt = bundle.context.get("remediation_attempt")
    if attempt:
        target = attempt.get("target", "")
        kind, _, name = target.partition("/")
        prior = [c for c in bundle.changes if c.object_ref == target]
        latest = max(prior, key=lambda c: c.committed_at or bundle.window_start) if prior else None
        fld = latest.field if latest else "unknown"
        applied = str(attempt.get("applied_value"))
        leaf = fld.rsplit(".", 1)[-1]
        crash_sigs = [s for s in sigs if s.mode in ("service_crash", "service_down", "no_healthy_upstream")
                      and (s.upstream in (name, None))]
        mentions = any(re.search(rf"{re.escape(leaf)}\s*=\s*{re.escape(applied)}\b", lg.message)
                       for lg in bundle.logs)
        ch = ChangeEvent(id=f"platform-{attempt.get('action', 'action')}", source="platform",
                         object_kind=kind, object_name=name, field=fld,
                         previous_value=latest.current_value if latest else None, current_value=applied,
                         author="cha-bagan-ops (earlier remediation)", committed_at=parse_ts(attempt.get("at")),
                         message=str(attempt.get("note", "")))
        cands.append(Candidate(f"cand-{len(cands) + 1}", target, fld, ch.previous_value, applied, ch,
                               "invalid_value_applied",
                               {"mechanism": mentions or bool(crash_sigs), "direction": True,
                                "before_onset": True, "binding": bool(crash_sigs)},
                               _evidence_for(crash_sigs, bundle, None, symptom), 1))

    # Choose: valid, non-amplifier candidates; earliest stage, then most recent.
    pool = [c for c in cands if c.valid and c.mechanism != "retry_amplification"]
    pool.sort(key=lambda c: (c.stage, -(_effective(c.change).timestamp() if c.change and _effective(c.change)
                                        else 0)))
    chosen = pool[0] if pool else None
    ruled_out: list[dict] = []
    for c in cands:
        if c is chosen:
            c.verdict = "chosen"
        elif chosen and c.change and chosen.change and c.change.commit_sha and (
                c.change.commit_sha == chosen.change.commit_sha):
            c.verdict = "co-changed"
            c.why = f"changed in the same commit {c.change.commit_sha}"
        elif c.mechanism == "retry_amplification" and c.valid:
            c.verdict = "contributing"
            c.why = "retries amplify failures (more attempts, more load); they do not originate them"
        elif not c.valid or chosen:
            c.verdict = "ruled_out"
            c.why = _why_not(c, chosen)
            ruled_out.append({"what": _label(c), "why": c.why, "candidate_id": c.id})
    for ch in bundle.changes:
        if ch.id not in used:
            why = "no observed failure mechanism points at this object or field"
            if attempt and attempt.get("target") == ch.object_ref and str(attempt.get("applied_value")) == str(
                    ch.previous_value):
                why = (f"rolling back to its previous value {ch.previous_value} is exactly what failed "
                       f"(platform remediation at {attempt.get('at')}); do not repeat it")
            ruled_out.append({"what": f"{ch.id} {ch.object_ref} {ch.field} {ch.previous_value}->{ch.current_value}",
                              "why": why})
    ruled_out += _alternatives(bundle, sigs, chosen)

    unknowns: list[str] = []
    missing: list[str] = []
    if chosen:
        if not chosen.checks["before_onset"]:
            unknowns.append(f"timing: {chosen.change.commit_sha if chosen.change else chosen.object} reached the "
                            f"cluster after the first failure ({onset.isoformat()}); the fixture's times "
                            "contradict each other (Section 17 item 10)")
        kinds = {_kind(bundle, e) for e in chosen.evidence}
        for need in ("metric", "log", "span"):
            if need not in kinds:
                unknowns.append(f"no {need} evidence links directly to this cause")
        state = "ATTRIBUTED"
        question = None
    else:
        state = "NEEDS_REVIEW"
        genuine = sorted({s.upstream for s in sigs if s.mode == "upstream_error" and s.upstream
                          and s.reporter == "destination"})
        if genuine:
            missing.append(f"a configuration change that explains genuine 5xx answers from {', '.join(genuine)} "
                           "(seen at reporter=destination)")
        if not any(s.kind == "span" for s in sigs):
            missing.append("a trace span on the failing path")
        if not any(s.kind == "log" for s in sigs):
            missing.append("a log line that names the failure mode")
        if not cands:
            missing.append("any change event on an object the evidence points at")
        question = ("Which change or dependency explains the failures? The evidence does not support a specific "
                    "object, field and value.")
    return Attribution(state, cands, chosen, ruled_out, _distinguishing(bundle, chosen, reading),
                       missing, unknowns, question, onset)


def _kind(bundle: Bundle, eid: str) -> str:
    if any(m.id == eid for m in bundle.metrics):
        return "metric"
    if any(lg.id == eid for lg in bundle.logs):
        return "log"
    if any(s.id == eid for s in bundle.spans):
        return "span"
    return "change"


def _label(c: Candidate) -> str:
    ref = c.change.commit_sha or c.change.id if c.change else ""
    return f"{ref} {c.object} {c.field} {c.old}->{c.new}".strip()


def _why_not(c: Candidate, chosen: Candidate | None) -> str:
    if not c.checks["mechanism"]:
        return "the evidence does not show this mechanism"
    if not c.checks["direction"]:
        if c.mechanism in ("upstream_overflow", "rate_limited"):
            return "raised the limit; wrong direction for an overflow"
        return "moved the value the wrong way for this failure"
    if not c.checks["binding"]:
        return "the limit is not being hit in this window"
    if chosen:
        return f"superseded: {_label(chosen)} explains the same failures"
    return "not supported by the evidence"


def _alternatives(bundle: Bundle, sigs: list[Signal], chosen: Candidate | None) -> list[dict]:
    """The reflex readings the evidence rules out (Figure 3)."""
    out: list[dict] = []
    if not chosen:
        return out
    if chosen.mechanism == "upstream_overflow":
        host = chosen.object.split("/", 1)[1]
        ready = [m for m in bundle.metrics if m.name == "kube_deployment_status_replicas_ready"
                 and m.labels.get("deployment") == host and m.value > 0]
        ok_server = [s for s in bundle.spans if s.service == host and s.span_kind == "SERVER" and s.status_code == "OK"]
        if ready or ok_server:
            proof = []
            if ready:
                proof.append(f"{int(ready[0].value)} replicas ready ({ready[0].id})")
            if ok_server:
                proof.append(f"its SERVER spans return OK ({ok_server[0].id})")
            out.append({"what": f"{host} is down", "why": "; ".join(proof)})
        callers = sorted({s.caller for s in sigs if s.mode == "upstream_overflow" and s.caller})
        if callers:
            out.append({"what": f"restart or scale {callers[0]}",
                        "why": f"UO is raised by {callers[0]}'s own sidecar (reporter=source): the configured "
                               "limit is the constraint, not the caller"})
    if chosen.mechanism == "pod_crashloop":
        ready = [m for m in bundle.metrics if m.name == "kube_deployment_status_replicas_ready"]
        spec = [m for m in bundle.metrics if m.name == "kube_deployment_spec_replicas"]
        if ready and spec:
            out.append({"what": f"{ready[0].labels.get('deployment')} is broken",
                        "why": f"{int(ready[0].value)} of {int(spec[0].value)} replicas are ready; only "
                               f"{chosen.object.split('/', 1)[1]} is failing"})
    if chosen.mechanism == "canary_regression":
        out.append({"what": "the stable service is broken",
                    "why": "the failures carry the canary subset; stable traffic is inside its objective"})
    return out


def _distinguishing(bundle: Bundle, chosen: Candidate | None, reading: str) -> str | None:
    if not chosen:
        return None
    names = {m.name for m in bundle.metrics}
    if chosen.mechanism == "upstream_overflow":
        for name in OVERFLOW_SIGNAL.get(reading, OVERFLOW_SIGNAL["part1"]):
            if name in names:
                return name
        if any(m.name == "istio_requests_total" and m.labels.get("response_flags") == "UO" for m in bundle.metrics):
            return 'istio_requests_total{response_flags="UO"}'
        return "response_flags=UO on the caller's CLIENT span (Envoy cluster stats not exported)"
    return {
        "rate_limited": "envoy_http_local_rate_limited",
        "canary_regression": 'http_requests_errors_total{rollout="canary"}',
        "pod_crashloop": "kube_pod_status_ready",
        "invalid_value_applied": "kube_deployment_status_replicas_ready",
    }.get(chosen.mechanism)
