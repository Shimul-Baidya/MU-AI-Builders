"""R2/R10: turn raw spans, logs and metrics into failure signals (deterministic rules).

Every 503 is not the same failure. Envoy response flags say which one (Appendix B,
Section 17 items 7-8): UO overflow of a limit *we configured* (raised by the caller's sidecar,
reporter=source), UH no healthy upstream (ejection), UT timeout (504), RL local rate limit
(429), URX retries exhausted, '-' a genuine upstream error. Logs without flags are mapped by
phrase. This is the rules path; the LLM adapter reads the same text as untrusted data.

Hosts are matched by exact name after normalising Envoy cluster names
(outbound|8080||ledger-service.payments.svc.cluster.local -> ledger-service), never by
similarity: fx-rates-service and fx-rates-cache stay different services.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from core.model import Bundle

FLAG_MODES = {
    "UO": "upstream_overflow",
    "UH": "no_healthy_upstream",
    "UT": "upstream_timeout",
    "RL": "rate_limited",
    "URX": "retry_exhausted",
    "UC": "upstream_connection_termination",
    "UF": "upstream_connection_failure",
}
LOG_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"reset reason: overflow|pending.{0,20}overflow", re.I), "upstream_overflow"),
    (re.compile(r"no healthy upstream", re.I), "no_healthy_upstream"),
    (re.compile(r"local_rate_limited|rate[ _-]?limited", re.I), "rate_limited"),
    (re.compile(r"retr(y|ies) exhausted", re.I), "retry_exhausted"),
    (re.compile(r"CrashLoopBackOff|Back-off restarting", re.I), "pod_crashloop"),
    (re.compile(r"upstream request timeout|deadline exceeded", re.I), "upstream_timeout"),
    (re.compile(r"upstream returned 5\d\d", re.I), "upstream_error"),
    (re.compile(r"\bpanic\b|\bfatal\b", re.I), "service_crash"),
    (re.compile(r"self-heal", re.I), "controller_self_heal"),
]
METRIC_MODES = {
    "envoy_cluster_upstream_cx_overflow": "upstream_overflow",
    "envoy_cluster_upstream_rq_pending_overflow": "upstream_overflow",
    "envoy_cluster_upstream_rq_active_overflow": "upstream_overflow",
    "envoy_http_local_rate_limited": "rate_limited",
    "envoy_cluster_outlier_detection_ejections_active": "no_healthy_upstream",
    "envoy_cluster_upstream_rq_retry": "retry_amplification",
    "envoy_cluster_upstream_rq_retry_limit_exceeded": "retry_exhausted",
}


@dataclass(frozen=True)
class Signal:
    mode: str
    kind: str  # metric | log | span
    evidence_id: str
    upstream: str | None = None
    caller: str | None = None
    pod: str | None = None
    subset: str | None = None
    reporter: str | None = None
    resource: str | None = None
    value: float | None = None


def host_of(value) -> str | None:
    """Exact service name from an Envoy cluster, a DNS name or host:port."""
    if not value:
        return None
    s = str(value)
    if "||" in s:
        s = s.split("||", 1)[1]
    s = s.split(":", 1)[0]
    return s.split(".", 1)[0] or None


def parse_log_fields(message: str) -> dict:
    try:
        parsed = json.loads(message)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _log_mode(fields: dict, message: str) -> str | None:
    flag = fields.get("response_flags")
    if flag in FLAG_MODES:
        return FLAG_MODES[flag]
    text = str(fields.get("msg") or message)
    for pattern, mode in LOG_RULES:
        if pattern.search(text):
            return mode
    return None


def signals(bundle: Bundle) -> list[Signal]:
    out: list[Signal] = []
    by_span_id = {s.span_id: s for s in bundle.spans}
    for s in bundle.spans:
        a = s.attributes
        parent = by_span_id.get(s.parent_span_id or "")
        # A SERVER error is the callee's own answer only when a CLIENT span called it;
        # otherwise it is the symptom propagating up the edge path.
        propagated = s.span_kind == "SERVER" and not (parent and parent.span_kind == "CLIENT")
        code = a.get("http.response.status_code", a.get("http.status_code"))
        flag = a.get("response_flags")
        upstream = host_of(a.get("upstream_cluster") or a.get("server.address")) if s.span_kind == "CLIENT" else (
            s.service)
        subset = a.get("subset") or a.get("rollout")
        pod = a.get("k8s.pod.name")
        mode = FLAG_MODES.get(flag) if flag else None
        if str(a.get("http.response.header.x-envoy-ratelimited", "")).lower() == "true":
            mode = "rate_limited"
        if mode is None and s.status_code == "ERROR" and code and int(code) >= 500 and not propagated:
            mode = "upstream_error"
        if mode:
            out.append(Signal(mode, "span", s.id, upstream=upstream, caller=s.service, pod=pod,
                              subset=subset, reporter="source" if s.span_kind == "CLIENT" else "destination"))
    for log in bundle.logs:
        f = log.fields
        mode = _log_mode(f, log.message)
        if mode:
            out.append(Signal(mode, "log", log.id,
                              upstream=host_of(f.get("upstream_cluster") or f.get("upstream")),
                              caller=log.service, pod=f.get("pod"), subset=f.get("subset"),
                              reporter=f.get("reporter"), resource=f.get("resource")))
        elif f.get("resource"):
            out.append(Signal("config_activity", "log", log.id, caller=log.service, resource=f.get("resource")))
    callers_saw_5xx = {m.labels.get("destination_service") for m in bundle.metrics
                       if m.name == "istio_requests_total" and m.value and m.labels.get("reporter") == "source"
                       and str(m.labels.get("response_code", "")).startswith("5")}
    for m in bundle.metrics:
        lab = m.labels
        mode = METRIC_MODES.get(m.name)
        if m.name == "istio_requests_total" and lab.get("response_flags") in FLAG_MODES:
            mode = FLAG_MODES[lab["response_flags"]]
        if m.name.endswith("errors_total") and lab.get("rollout") and lab.get("rollout") != "stable":
            mode = "canary_errors"
        if m.name == "kube_pod_status_ready" and m.value == 0:
            mode = "pod_not_ready"
        if m.name == "kube_deployment_status_replicas_ready" and m.value == 0:
            mode = "service_down"
        if m.name == "up" and m.value == 0:
            mode = "service_down"
        if m.name.startswith("argocd_") and str(lab.get("self_heal", "")).lower() == "true":
            mode = "controller_self_heal"
        if (m.name == "istio_requests_total" and lab.get("response_flags") == "-" and m.value
                and lab.get("reporter") == "destination" and str(lab.get("response_code", "")).startswith("5")
                and lab.get("destination_service") in callers_saw_5xx):
            mode = "upstream_error"  # the upstream's own answer: its caller's sidecar saw the same 5xx
        if mode and (m.value or mode in ("pod_not_ready", "service_down")):
            out.append(Signal(mode, "metric", m.id,
                              upstream=host_of(lab.get("cluster") or lab.get("destination_service")
                                               or lab.get("deployment")),
                              caller=lab.get("workload") or lab.get("source_workload") or lab.get("job"),
                              pod=lab.get("pod"), subset=lab.get("rollout"), reporter=lab.get("reporter"),
                              value=m.value))
    return out
