"""Correlate stage (R9): join log lines and spans by trace id and report every failed join as a gap."""

from __future__ import annotations

from core.model import Bundle


def correlate(bundle: Bundle) -> dict:
    spans: dict[str, list] = {}
    for s in bundle.spans:
        spans.setdefault(s.trace_id, []).append(s)
    logs: dict[str, list] = {}
    gaps: list[dict] = []
    for line in bundle.logs:
        if line.trace_id:
            logs.setdefault(line.trace_id, []).append(line)
        else:
            gaps.append({"kind": "log_without_trace_id", "record": line.id, "service": line.service})
    traces = []
    for trace_id in sorted(set(spans) | set(logs)):
        own, lines = spans.get(trace_id, []), logs.get(trace_id, [])
        known = {s.span_id for s in own}
        orphans = [s.id for s in own if s.parent_span_id and s.parent_span_id not in known]
        if not own:
            gaps.append({"kind": "trace_missing", "trace_id": trace_id, "logs": [x.id for x in lines]})
        for span_id in orphans:
            gaps.append({"kind": "parent_span_missing", "trace_id": trace_id, "record": span_id})
        traces.append({"trace_id": trace_id, "spans": [s.id for s in own], "logs": [x.id for x in lines],
                       "services": sorted({s.service for s in own} | {x.service for x in lines}),
                       "complete": bool(own) and not orphans})
    joined = sum(1 for t in traces if t["spans"] and t["logs"])
    return {"traces": traces, "gaps": gaps,
            "summary": {"traces": len(traces), "joined_logs_and_spans": joined, "gaps": len(gaps)}}
