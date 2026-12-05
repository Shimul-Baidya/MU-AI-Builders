"""Part II fixtures (fixtures/advanced/*.json) -> the domain Bundle (Anti-Corruption Layer).

The advanced format is what a real stack exports: 72 h of 1-minute cumulative counters (Prometheus
style, with resets and scrape gaps), OTLP traces and logs, and change events from four sources (git,
gitops, k8s_audit, feature_flag). The core keeps working on its own records:

- counters -> per-series increase over the decision window (the last N minutes before the window
  end; resets counted from zero, gaps skipped), as MetricSample evidence;
- the edge service's request counters -> request observations for the user-visible indicator
  (served = its own 2xx/5xx at reporter=destination; failed also = the 5xx its sidecar got back
  from its upstream calls, reporter=source, because those requests failed for the user);
- OTLP spans and logs -> Span / LogLine (typed attribute values flattened);
- change events -> ChangeEvent with an id, the object derived from the path, resource or flag.

Nothing here knows a scenario letter, record id or outcome.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from core.model import Bundle, ChangeEvent, Histogram, LogLine, MetricSample, RequestObs, Span
from core.timeutil import parse_ts

DECISION_WINDOW_MINUTES = 5  # the same width as Part I's observation window
KINDS = {"destinationrules": "DestinationRule", "virtualservices": "VirtualService", "deployments": "Deployment",
         "configmaps": "ConfigMap", "services": "Service", "gateways": "Gateway", "sidecars": "Sidecar",
         "peerauthentications": "PeerAuthentication", "envoyfilters": "EnvoyFilter"}
SPAN_KINDS = {1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}


def is_advanced(data: dict) -> bool:
    return "counters" in data and "request_observations" not in data


def increase(values: list, first: int, last: int, kind: str = "counter") -> float:
    """Counter increase between two point indexes; a drop is a reset (count from zero); None is a gap."""
    if kind == "gauge":
        vals = [v for v in values[first:last + 1] if v is not None]
        return float(vals[-1]) if vals else 0.0
    total, prev = 0.0, None
    for v in values[first:last + 1]:
        if v is None:
            continue
        if prev is not None:
            total += v - prev if v >= prev else v
        prev = v
    return total


def step_increases(values: list) -> list[float | None]:
    """One increase per step. A drop is a reset (count from zero). None is a gap: no data, and the
    increase across the gap is not counted either (it cannot be placed in a minute)."""
    out: list[float | None] = []
    prev = None
    for v in values:
        if v is None:
            out.append(None)
            prev = None
            continue
        out.append(None if prev is None else float(v - prev if v >= prev else v))
        prev = v
    return out


def _histograms(counters: list[dict], step_seconds: int) -> list[Histogram]:
    """Cumulative *_bucket counters with an "le" label, grouped by series (all labels but "le")."""
    groups: dict[tuple, dict] = {}
    for s in counters:
        labels = {k: str(v) for k, v in (s.get("labels") or {}).items()}
        if not str(s.get("name", "")).endswith("_bucket") or "le" not in labels:
            continue
        le = labels.pop("le")
        key = (s["name"], tuple(sorted(labels.items())))
        g = groups.setdefault(key, {"labels": labels, "buckets": {}})
        g["buckets"][le] = step_increases(s.get("values") or [])
    return [Histogram(name=name.removesuffix("_bucket"), labels=g["labels"], step_seconds=step_seconds,
                      buckets=g["buckets"]) for (name, _), g in groups.items()]


def _otlp_value(v: dict):
    for k in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if k in v:
            return int(v[k]) if k == "intValue" else v[k]
    return None


def _attrs(items: list[dict]) -> dict:
    return {a["key"]: _otlp_value(a.get("value") or {}) for a in items or []}


def _ts(nanos) -> datetime | None:
    if nanos in (None, ""):
        return None
    from datetime import timezone
    return datetime.fromtimestamp(int(nanos) / 1e9, tz=timezone.utc)


def _object_of(c: dict) -> tuple[str, str]:
    if c.get("path"):
        folder, _, file = str(c["path"]).rpartition("/")
        kind = KINDS.get(folder.rsplit("/", 1)[-1].lower(), folder.rsplit("/", 1)[-1].rstrip("s").title())
        return kind, file.rsplit(".", 1)[0]
    if c.get("resource"):
        kind, _, name = str(c["resource"]).partition("/")
        return KINDS.get(kind.lower() + "s", kind.title()), name
    if c.get("flag"):
        return "FeatureFlag", str(c["flag"])
    if c.get("app"):
        return "Application", str(c["app"])
    return "", ""


def _change(n: int, c: dict) -> ChangeEvent:
    kind, name = _object_of(c)
    source = str(c.get("source") or "git")
    field = c.get("field") or ("state" if source == "feature_flag" else "image" if c.get("image")
                               else c.get("verb") or c.get("event") or "")
    known = {"source", "at", "repo", "sha", "author", "merged_by", "path", "field", "previous", "current",
             "message", "flag", "resource", "app"}
    return ChangeEvent(
        id=f"CHG-{n:03d}", source=source, object_kind=kind, object_name=name, field=str(field),
        previous_value=None if c.get("previous") is None else str(c["previous"]),
        current_value=str(c["image"]) if c.get("image") and c.get("current") is None
        else None if c.get("current") is None else str(c["current"]),
        author=c.get("author") or c.get("user") or c.get("actor") or c.get("initiated_by"),
        committed_at=parse_ts(c.get("at")), message=str(c.get("message") or c.get("note") or ""),
        commit_sha=c.get("sha") or c.get("revision"), repository=c.get("repo"), path=c.get("path"),
        merged_by=c.get("merged_by"), extra={k: v for k, v in c.items() if k not in known})


def counter_window(data: dict) -> tuple[datetime, int, list[dict]]:
    """(start, step seconds, raw cumulative series) for the R8 evaluator (core/slo/counters.py)."""
    window = data["window"]
    return parse_ts(window["start"]), int(window.get("step_seconds", 60)), list(data.get("counters") or [])


def parse_advanced(data: dict, source: str = "") -> Bundle:
    window = data["window"]
    start, end = parse_ts(window["start"]), parse_ts(window["end"])
    step = timedelta(seconds=int(window.get("step_seconds", 60)))
    context = dict(data.get("context") or {})
    points = max((len(s.get("values") or []) for s in data.get("counters") or []), default=0)
    last = points - 1
    first = max(0, last - DECISION_WINDOW_MINUTES)
    w_start = start + step * first if points else end - timedelta(minutes=DECISION_WINDOW_MINUTES)
    w_end = start + step * last if points else end
    letter = str(data.get("scenario", "X"))

    metrics: list[MetricSample] = []
    for n, s in enumerate(data.get("counters") or [], start=1):
        labels = {k: str(v) for k, v in (s.get("labels") or {}).items()}
        if s["name"].startswith("envoy_cluster_") and "reporter" not in labels:
            labels["reporter"] = "source"  # Envoy cluster stats come from the calling workload's sidecar
        metrics.append(MetricSample(id=f"MET-{letter}{n}", name=str(s["name"]), labels=labels,
                                    window_start=w_start, window_end=w_end, type=str(s.get("type", "counter")),
                                    value=increase(s.get("values") or [], first, last, s.get("type", "counter"))))

    # the edge service: the destination with the most served requests
    served = [m for m in metrics if m.name == "istio_requests_total" and m.labels.get("reporter") == "destination"
              and not ({"pod", "route"} & set(m.labels))]
    by_service: dict[str, float] = {}
    for m in served:
        by_service[m.labels.get("destination_service", "")] = by_service.get(m.labels.get("destination_service", ""),
                                                                             0) + m.value
    edge = max(by_service, key=by_service.get) if by_service else ""
    ok = sum(m.value for m in served if m.labels.get("destination_service") == edge
             and m.labels.get("response_code", "").startswith(("2", "3")))
    failed = sum(m.value for m in served if m.labels.get("destination_service") == edge
                 and m.labels.get("response_code", "").startswith("5"))
    failed += sum(m.value for m in metrics if m.name == "istio_requests_total" and m.labels.get("reporter") == "source"
                  and m.labels.get("source_workload") == edge and m.labels.get("response_code", "").startswith("5"))
    routes = [m.labels["route"] for m in metrics if m.labels.get("destination_service") == edge and "route" in m.labels]
    route = max(set(routes), key=routes.count) if routes else "/"
    total = int(ok + failed)
    span_seconds = max(1.0, (w_end - w_start).total_seconds())
    requests = [RequestObs(id=f"REQ-{i:06d}", ts=w_start + timedelta(seconds=span_seconds * i / max(total, 1)),
                           route=route, service=edge, outcome="error" if i < failed else "success",
                           attempt_number=1, is_canary=False, mesh_rejected=False)
                for i in range(total)]

    logs: list[LogLine] = []
    for rl in (data.get("otlp") or {}).get("logs", {}).get("resourceLogs", []):
        service = str(_attrs((rl.get("resource") or {}).get("attributes")).get("service.name") or "")
        for sl in rl.get("scopeLogs", []):
            for rec in sl.get("logRecords", []):
                body = _otlp_value(rec.get("body") or {})
                attrs = _attrs(rec.get("attributes"))
                logs.append(LogLine(id=f"LOG-{letter}{len(logs) + 1}", ts=_ts(rec.get("timeUnixNano")),
                                    service=service, level=str(rec.get("severityText") or "").lower(),
                                    message=str(body or ""), trace_id=rec.get("traceId") or None,
                                    fields={k: v for k, v in attrs.items() if v is not None}))
    spans: list[Span] = []
    for rs in (data.get("otlp") or {}).get("traces", {}).get("resourceSpans", []):
        service = str(_attrs((rs.get("resource") or {}).get("attributes")).get("service.name") or "")
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                code = (sp.get("status") or {}).get("code")
                spans.append(Span(id=f"SPN-{letter}{len(spans) + 1}", trace_id=str(sp.get("traceId", "")),
                                  span_id=str(sp.get("spanId", "")), parent_span_id=sp.get("parentSpanId") or None,
                                  service=service, span_kind=SPAN_KINDS.get(sp.get("kind"), str(sp.get("kind", ""))),
                                  status_code="ERROR" if code == 2 else "OK" if code == 1 else "UNSET",
                                  attributes=_attrs(sp.get("attributes"))))
    changes = [_change(n, c) for n, c in enumerate(data.get("change_events") or [], start=1)]
    gaps: dict[tuple[int, int], int] = {}
    for s in data.get("counters") or []:
        vals, i = s.get("values") or [], 0
        while i < len(vals):
            if vals[i] is None:
                j = i
                while j + 1 < len(vals) and vals[j + 1] is None:
                    j += 1
                gaps[(i, j)] = gaps.get((i, j), 0) + 1
                i = j
            i += 1
    context["scrape_gaps"] = [{"from": (start + step * a).isoformat(), "to": (start + step * b).isoformat(),
                               "series": n} for (a, b), n in sorted(gaps.items())]
    context.setdefault("decision_time", w_end.isoformat())
    context["advanced"] = {"decision_window": [w_start.isoformat(), w_end.isoformat()], "edge_service": edge,
                           "points": points, "derived_requests": total}
    return Bundle(scenario=letter, title=str(data.get("title", "")), window_start=w_start, window_end=w_end,
                  requests_per_second=total / span_seconds, context=context, requests=requests, metrics=metrics,
                  logs=logs, spans=spans, changes=changes, source=source,
                  histograms=_histograms(data.get("counters") or [], int(step.total_seconds())))
