"""Fixture telemetry adapter (Anti-Corruption Layer): organiser JSON -> core.model records.

Reads the compact format (docs/FIXTURE_FORMAT.md): request rows are positional columns,
ids are derived (REQ- + one-based row position, zero-padded to five digits) and timestamps
are integer seconds after window.start. Scenarios are looked up through index.json by their
`id` field, never by file name, so renamed or regenerated fixtures still load.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from adapters import advanced
from core.classify import parse_log_fields
from core.model import Bundle, ChangeEvent, LogLine, MetricSample, RequestObs, Span
from core.timeutil import parse_ts

CHANGE_KEYS = {"id", "source", "object_kind", "object_name", "field", "previous_value", "current_value", "author",
               "committed_at", "message", "commit_sha", "repository", "path", "is_emergency", "merged_by",
               "merged_at", "synced_at"}
LOG_KEYS = {"id", "timestamp", "service", "level", "message", "trace_id"}


class UnknownScenario(LookupError):
    pass


def reading_dir(root: Path, reading: str) -> Path:
    return root / "corrected" if reading == "corrected" and (root / "corrected").is_dir() else root


def scenario_index(root: Path, reading: str) -> dict[str, Path]:
    base = reading_dir(root, reading)
    out: dict[str, Path] = {}
    for idx in [base / "index.json", root / "advanced" / "index.json"]:
        if not idx.is_file():
            continue
        data = json.loads(idx.read_text())
        for s in data.get("scenarios", []):
            out.setdefault(str(s["id"]), idx.parent / s["file"])
    return out


def _str(v) -> str | None:
    return None if v is None else str(v)


def _change(c: dict, default_source: str = "git") -> ChangeEvent:
    return ChangeEvent(
        id=str(c["id"]), source=str(c.get("source") or default_source), object_kind=str(c.get("object_kind", "")),
        object_name=str(c.get("object_name", "")), field=str(c.get("field", "")),
        previous_value=_str(c.get("previous_value")), current_value=_str(c.get("current_value")),
        author=c.get("author"), committed_at=parse_ts(c.get("committed_at")), message=str(c.get("message") or ""),
        commit_sha=c.get("commit_sha"), repository=c.get("repository"), path=c.get("path"),
        is_emergency=bool(c.get("is_emergency")), merged_by=c.get("merged_by"),
        merged_at=parse_ts(c.get("merged_at")), synced_at=parse_ts(c.get("synced_at")),
        extra={k: v for k, v in c.items() if k not in CHANGE_KEYS})


def parse(data: dict, source: str = "") -> Bundle:
    if advanced.is_advanced(data):  # Part II: counters + OTLP + four change sources
        return advanced.parse_advanced(data, source)
    window = data["window"]
    start, end = parse_ts(window["start"]), parse_ts(window["end"])
    ro = data.get("request_observations") or {}
    cols = ro.get("columns") or []
    rows = ro.get("rows") or []
    ix = {c: i for i, c in enumerate(cols)}
    width = max(5, len(str(len(rows))))

    def col(row, name, default=None):
        i = ix.get(name)
        return row[i] if i is not None and i < len(row) else default

    requests = [RequestObs(
        id=f"REQ-{n:0{width}d}", ts=start + timedelta(seconds=float(col(r, "timestamp", 0))),
        route=str(col(r, "route", "")), service=str(col(r, "service", "")), outcome=str(col(r, "outcome", "")),
        attempt_number=int(col(r, "attempt_number", 1) or 1), is_canary=bool(col(r, "is_canary", False)),
        mesh_rejected=bool(col(r, "mesh_rejected", False)), latency_ms=col(r, "latency_ms"))
        for n, r in enumerate(rows, start=1)]
    metrics = [MetricSample(id=str(m["id"]), name=str(m["name"]), labels={k: str(v) for k, v in
                                                                         (m.get("labels") or {}).items()},
                            window_start=parse_ts(m.get("window_start")), window_end=parse_ts(m.get("window_end")),
                            value=float(m.get("value") or 0), type=str(m.get("type", "counter")))
               for m in data.get("metric_series", [])]
    logs = []
    for lg in data.get("log_lines", []):
        message = str(lg.get("message") or "")
        fields = parse_log_fields(message)
        fields.update({k: v for k, v in lg.items() if k not in LOG_KEYS and v is not None})
        logs.append(LogLine(id=str(lg["id"]), ts=parse_ts(lg.get("timestamp")), service=str(lg.get("service", "")),
                            level=str(lg.get("level", "")), message=message, trace_id=lg.get("trace_id"),
                            fields=fields))
    spans = [Span(id=str(s["id"]), trace_id=str(s.get("trace_id", "")), span_id=str(s.get("span_id", "")),
                  parent_span_id=s.get("parent_span_id"), service=str(s.get("service", "")),
                  span_kind=str(s.get("span_kind", "")), status_code=str(s.get("status_code", "")),
                  attributes=dict(s.get("attributes") or {})) for s in data.get("trace_spans", [])]
    changes = [_change(c) for c in data.get("config_revisions", [])]
    for key, src in (("change_events", None), ("feature_flag_changes", "feature_flag"),
                     ("k8s_audit_events", "k8s_audit"), ("gitops_events", "gitops")):
        changes += [_change(c, src or c.get("source", "git")) for c in data.get(key, []) if "id" in c]
    return Bundle(scenario=str(data.get("scenario", "")), title=str(data.get("title", "")), window_start=start,
                  window_end=end, requests_per_second=float(window.get("requests_per_second") or 0),
                  context=dict(data.get("context") or {}), requests=requests, metrics=metrics, logs=logs,
                  spans=spans, changes=changes, source=source)


class FixtureSource:
    """TelemetrySource port over a fixtures directory."""

    name = "fixtures"

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def scenarios(self, reading: str) -> list[str]:
        return sorted(scenario_index(self.root, reading))

    def load(self, ref: str, reading: str) -> tuple[Bundle, bytes]:
        path = scenario_index(self.root, reading).get(str(ref))
        if path is None or not path.is_file():
            raise UnknownScenario(f"scenario {ref!r} is not in {reading_dir(self.root, reading)}/index.json")
        raw = path.read_bytes()
        return parse(json.loads(raw), source=str(path)), raw
