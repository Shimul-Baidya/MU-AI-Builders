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
MESH_KINDS = {"DestinationRule", "VirtualService", "Gateway", "Sidecar", "EnvoyFilter", "PeerAuthentication"}
WRITE_VERBS = {"create", "update", "patch", "delete", "apply", "replace"}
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
    sources_searched: list[dict] = field(default_factory=list)
    verification: dict | None = None  # observed in telemetry when a revert already reached the cluster
    precedents: list[dict] = field(default_factory=list)  # earlier operator corrections that shaped this decision
    suspects: list[dict] = field(default_factory=list)  # not proven, not ruled out: a human decides


def stem(service: str) -> str:
    """'ledger-service' -> 'ledger': how flags, configmaps and file names refer to a service."""
    return service.split("-")[0].lower()


def is_write(ch: ChangeEvent) -> bool:
    """A Kubernetes read (get/list/watch) is not a change."""
    return ch.source != "k8s_audit" or str(ch.extra.get("verb", ch.field)).lower() in WRITE_VERBS


LIMIT_FIELD = re.compile(r"connectionPool|max[A-Z]|[Ll]imit")


def _number(v) -> float | None:
    try:
        return float(str(v))
    except (TypeError, ValueError):
        return None


def unproven_suspect(bundle: Bundle, ch: ChangeEvent) -> dict | None:
    """A cut to a capacity limit on a service the edge service calls, when no mechanism was observed.

    Saying "ruled out" would claim the cut is harmless; the data only fails to show it binding. So it is
    listed as an unproven suspect, with what was and was not observed, and a human decides."""
    if not is_write(ch) or ch.object_kind not in MESH_KINDS or not LIMIT_FIELD.search(ch.field or ""):
        return None
    old, new = _number(ch.previous_value), _number(ch.current_value)
    if old is None or new is None or new >= old:
        return None
    edge = (bundle.context.get("advanced") or {}).get("edge_service") or bundle.edge_service
    callees = {m.labels["destination_service"] for m in bundle.metrics if m.labels.get("reporter") == "source"
               and m.labels.get("source_workload") == edge and m.labels.get("destination_service")}
    dest = next((d for d in sorted(callees) if d == ch.object_name or stem(d) == stem(ch.object_name)), None)
    if not dest:
        return None
    overflow = sum(m.value for m in bundle.metrics if "overflow" in m.name
                   and any(dest in str(v) for v in m.labels.values()))
    failed = sum(m.value for m in bundle.metrics if m.name == "istio_requests_total"
                 and m.labels.get("reporter") == "source" and m.labels.get("destination_service") == dest
                 and m.labels.get("response_code", "").startswith("5"))
    when = ch.committed_at.isoformat() if ch.committed_at else "an unknown time"
    return {"change_id": ch.id, "what": f"{ch.id} {ch.object_ref} {ch.field} {ch.previous_value}->{ch.current_value}",
            "object": ch.object_ref, "field": ch.field, "old": ch.previous_value, "new": ch.current_value,
            "why": (f"unproven: {edge} calls {dest}, and this cut its limit from {ch.previous_value} to "
                    f"{ch.current_value} at {when}. Nothing observed shows the limit binding (overflow "
                    f"{overflow:g}, 5xx from {dest} {failed:g} in the decision window), so it is neither chosen "
                    "nor ruled out: confirm or rule it out")}


def _sources(bundle: Bundle) -> list[dict]:
    out: dict[str, dict] = {}
    for ch in bundle.changes:
        row = out.setdefault(ch.source, {"source": ch.source, "events": 0, "writes": 0})
        row["events"] += 1
        row["writes"] += int(is_write(ch))
    return [out[k] for k in sorted(out)]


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


def attribute(bundle: Bundle, sigs: list[Signal], reading: str, metric_cfg: dict,
              precedents: list[dict] | None = None) -> Attribution:
    """precedents: earlier operator corrections from other incidents ({object, field, incident_id, actor, ts,
    rationale}); R14 "reuse operator corrections". They rank a matching candidate first, or supply one when
    the rules found none, and every use is named in the result. They never override a guard."""
    failed = [r.ts for r in bundle.requests if r.failed]
    onset = min(failed) if failed else bundle.window_start
    symptom = _symptom_metrics(bundle, metric_cfg)
    cands: list[Candidate] = []
    used: set[str] = set()
    ruled_out: list[dict] = []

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

    # 7. Genuine 5xx from an upstream (no Envoy flag, seen at both reporters): the upstream answered with
    #    an error itself, so the mesh limits are not the cause. Look for a change to that service made
    #    outside the mesh config (a feature flag, a configmap patch, its own manifest), in any source.
    genuine = {s.upstream for s in sigs if s.mode == "upstream_error" and s.upstream and s.reporter == "destination"
               and s.kind == "metric"}
    for host in sorted(genuine):
        host_sigs = [s for s in sigs if s.mode == "upstream_error" and s.upstream == host]
        for ch in bundle.changes:
            if (ch.id in used or not is_write(ch) or ch.object_kind in MESH_KINDS
                    or stem(host) not in f"{ch.object_name} {ch.path or ''}".lower()):
                continue
            known = ch.previous_value is not None or ch.current_value is not None
            add(ch.object_ref, ch.field or "content", ch.previous_value, ch.current_value, ch, "upstream_change",
                {"mechanism": True, "direction": True, "before_onset": before_onset(ch), "binding": True},
                host_sigs, stage=1 if known else 2)

    # 9. A revert already merged and synced, yet the upstream keeps answering 5xx: the cause is removed and
    #    the symptom persists (metastable: retries keep it saturated). Never re-revert; shed load, hand over.
    observed = None
    for rev in bundle.changes:
        m = re.match(r'^Revert "(?P<orig>.+?)"', rev.message or "")
        if rev.source != "git" or not m or rev.object_name not in genuine:
            continue
        orig = next((c for c in bundle.changes if c.source == "git" and c.message == m["orig"]
                     and c.object_ref == rev.object_ref and c.field == rev.field), None)
        sync = next((c for c in bundle.changes if c.source == "gitops" and rev.commit_sha
                     and c.commit_sha == rev.commit_sha), None)
        if not orig or not sync:
            continue
        host_sigs = [s for s in sigs if s.mode == "upstream_error" and s.upstream == rev.object_name]
        cands[:] = [c for c in cands if not (c.change and c.change.id in (orig.id, rev.id))]  # read as one chain
        for n, c in enumerate(cands, start=1):
            c.id = f"cand-{n}"
        add(orig.object_ref, orig.field, orig.previous_value, orig.current_value, orig, "metastable",
            {"mechanism": True, "direction": True, "before_onset": True, "binding": True}, host_sigs, stage=0)
        used.update({rev.id, sync.id})
        ruled_out.append({"what": f"{rev.commit_sha} {rev.object_ref} {rev.field} {rev.previous_value}->"
                                  f"{rev.current_value}",
                          "why": f"the revert itself: merged and synced ({sync.commit_sha} at "
                                 f"{sync.committed_at.isoformat() if sync.committed_at else '?'}); reverting it "
                                 f"again would restore the bad value {orig.current_value}"})
        failing = sum(s.value or 0 for s in host_sigs)
        observed = {"cause_removed": True, "symptom_resolved": False, "observed": True,
                    "why": f"revert {rev.commit_sha} of {orig.commit_sha} is synced, yet {rev.object_name} still "
                           f"answers 503 at both reporters ({failing:,.0f} in the decision window): a metastable "
                           "retry storm keeps it saturated after the cause is gone"}

    # 8. App deploys (an image rolled out) before the onset: an app regression shows as application 5xx at
    #    both reporters. Ranked always; valid only when that evidence exists for the deployed service.
    for ch in bundle.changes:
        image = ch.extra.get("image")
        if not image or ch.id in used or not before_onset(ch):
            continue
        app = str(image).split(":")[0]
        app_sigs = [s for s in sigs if s.mode == "upstream_error" and s.upstream == app and s.kind == "metric"]
        add(f"Deployment/{app}", "image", ch.previous_value, str(image), ch, "app_regression",
            {"mechanism": bool(app_sigs), "direction": True, "before_onset": True, "binding": bool(app_sigs)},
            app_sigs, stage=3)

    # 10. Earlier operator corrections (R14). A matching candidate is ranked first; when no candidate names
    #     that object and field, a change event that does becomes one, labelled as coming from the human.
    used_precedents: list[dict] = []
    for p in precedents or []:
        hit = [c for c in cands if c.object == p.get("object") and c.field == p.get("field")]
        if not hit:
            for ch in bundle.changes:
                if ch.object_ref == p.get("object") and ch.field == p.get("field") and is_write(ch):
                    add(ch.object_ref, ch.field, ch.previous_value, ch.current_value, ch, "operator_precedent",
                        {"mechanism": True, "direction": True, "before_onset": before_onset(ch), "binding": True},
                        [], stage=4)
                    hit = [cands[-1]]
                    break
        for c in hit:
            c.checks["precedent"] = True
        if hit:
            used_precedents.append({**p, "candidate_id": hit[0].id})

    # Choose: valid, non-amplifier candidates; a human's earlier correction first, then earliest stage, then the
    # most recent.
    # an operator who named an amplifier as the cause before overrides that heuristic (labelled below)
    pool = [c for c in cands if c.valid and (c.mechanism != "retry_amplification" or c.checks.get("precedent"))]
    pool.sort(key=lambda c: (not c.checks.get("precedent"), c.stage,
                             -(_effective(c.change).timestamp() if c.change and _effective(c.change) else 0)))
    chosen = pool[0] if pool else None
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
            c.why = _why_not(c, chosen, sigs)
            ruled_out.append({"what": _label(c), "why": c.why, "candidate_id": c.id})
    suspects: list[dict] = []
    for ch in bundle.changes:
        if ch.id not in used:
            if not chosen and (suspect := unproven_suspect(bundle, ch)):
                suspects.append(suspect)
                continue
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
        for p in used_precedents:
            if p["candidate_id"] == chosen.id:
                unknowns.append(f"ranked by an earlier correction: {p.get('actor')} ({p.get('role')}) named "
                                f"{p.get('object')} {p.get('field')} on {p.get('incident_id')} at {p.get('ts')}"
                                + ("; no failure mechanism was observed for it here, so confirm or correct it"
                                   if chosen.mechanism == "operator_precedent" else
                                   "; the rules read retries as an amplifier, not an origin: confirm or correct it"
                                   if chosen.mechanism == "retry_amplification" else ""))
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
        for host in genuine:
            deps = sorted({f"{k}={v}" for lg in bundle.logs if lg.service == host
                           for k, v in lg.fields.items() if k.startswith("db.")})
            said = next((lg.message for lg in bundle.logs if lg.service == host and lg.level in ("error", "fatal")),
                        "")
            if deps or said:
                missing.append(f"{host}'s own dependency: {', '.join(deps) or 'unnamed'} ({said[:80]}). The cause "
                               "is outside the mesh: the 503s are its own answers, seen at both reporters with no "
                               "Envoy flag; a mesh config rollback would change nothing")
        for ch in bundle.changes:
            if ch.source == "git" and str(ch.commit_sha or "unknown").lower() == "unknown":
                missing.append(f"the change at {ch.committed_at.isoformat() if ch.committed_at else '?'} in "
                               f"{ch.repository or ch.source}: its commit history was rewritten ({ch.message}), so "
                               "the object, field and values are unknown")
        for gap in bundle.context.get("scrape_gaps") or []:
            missing.append(f"metrics: scrape gap, no data from {gap['from']} to {gap['to']} ({gap['series']} series)")
        question = ("Which change or dependency explains the failures? The evidence does not support a specific "
                    "object, field and value.")
        for s in suspects:
            missing.append(f"a signal that {s['object']} {s['field']} at {s['new']} binds (overflow or 5xx from "
                           "the service it limits)")
        if suspects:
            question += " Unproven suspect: " + "; ".join(s["what"] for s in suspects) + ". Confirm or rule it out."
    return Attribution(state, cands, chosen, ruled_out, _distinguishing(bundle, chosen, reading),
                       missing, unknowns, question, onset, _sources(bundle),
                       observed if chosen and chosen.mechanism == "metastable" else None, used_precedents,
                       suspects)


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


def _why_not(c: Candidate, chosen: Candidate | None, sigs: list[Signal] = ()) -> str:
    if c.mechanism == "app_regression" and not c.checks["mechanism"]:
        if any(s.mode == "upstream_overflow" and s.reporter == "source" for s in sigs):
            return ("discriminator: the 503s carry Envoy flag UO at reporter=source (the caller's own sidecar "
                    "refused them; the upstream never saw them). An app deploy would show application 503s at "
                    "both reporters with no flag, and those are absent")
        return "no application 5xx from the deployed service at both reporters"
    if c.mechanism == "upstream_change" and chosen and chosen is not c:
        return (f"also touches the failing service, but {_label(chosen)} has a recorded before/after value; "
                "this one's diff is not recorded (check it by hand)")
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
        stable = [q for q in bundle.requests if not q.is_canary]
        failed = sum(1 for q in stable if q.failed)
        rate = (f"{failed / len(stable):.2%} ({failed:,} of {len(stable):,})" if stable
                else "unknown (no stable requests)")
        out.append({"what": "the stable service is broken",
                    "why": f"the failures carry the canary subset; stable traffic fails at {rate}"})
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
