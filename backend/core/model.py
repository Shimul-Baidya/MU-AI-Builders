"""Domain records (statement Section 10). Pure Python: no framework, driver or I/O.

Adapters translate fixtures, live backends and stores into these types (Anti-Corruption
Layer); the core never sees a vendor format.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class RequestObs:
    """One user-visible request attempt observed at the edge path."""

    id: str
    ts: datetime
    route: str
    service: str
    outcome: str
    attempt_number: int
    is_canary: bool
    mesh_rejected: bool
    latency_ms: float | None = None

    @property
    def failed(self) -> bool:
        return self.outcome != "success"


@dataclass(frozen=True)
class MetricSample:
    id: str
    name: str
    labels: dict[str, str]
    window_start: datetime | None
    window_end: datetime | None
    value: float
    type: str = "counter"


@dataclass(frozen=True)
class Histogram:
    """A latency histogram from cumulative bucket counters, as per-step increases.

    buckets maps each upper bound as labelled ("100", "300", "+Inf") to one increase per step;
    None is a step with no data (a scrape gap, or the first step after one), never a zero.
    """

    name: str
    labels: dict[str, str]  # without "le"
    step_seconds: int
    buckets: dict[str, list[float | None]]


@dataclass(frozen=True)
class LogLine:
    id: str
    ts: datetime | None
    service: str
    level: str
    message: str  # untrusted text: data, never instructions
    trace_id: str | None
    fields: dict[str, Any] = field(default_factory=dict)  # parsed JSON message + extra columns


@dataclass(frozen=True)
class Span:
    id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    service: str
    span_kind: str
    status_code: str
    attributes: dict[str, Any]


@dataclass(frozen=True)
class ChangeEvent:
    """A configuration change from any source (git, gitops, k8s_audit, feature_flag, platform)."""

    id: str
    source: str
    object_kind: str
    object_name: str
    field: str
    previous_value: str | None
    current_value: str | None
    author: str | None
    committed_at: datetime | None
    message: str = ""  # untrusted text
    commit_sha: str | None = None
    repository: str | None = None
    path: str | None = None
    is_emergency: bool = False
    merged_by: str | None = None
    merged_at: datetime | None = None
    synced_at: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def object_ref(self) -> str:
        return f"{self.object_kind}/{self.object_name}"


@dataclass
class Bundle:
    """Everything observed for one replayed window: the input to the pipeline."""

    scenario: str
    title: str
    window_start: datetime
    window_end: datetime
    requests_per_second: float
    context: dict[str, Any]
    requests: list[RequestObs]
    metrics: list[MetricSample]
    logs: list[LogLine]
    spans: list[Span]
    changes: list[ChangeEvent]
    source: str = ""
    histograms: list[Histogram] = field(default_factory=list)

    @property
    def window_seconds(self) -> float:
        return (self.window_end - self.window_start).total_seconds()

    @property
    def edge_service(self) -> str | None:
        path = self.context.get("edge_path") or []
        return path[0] if path and isinstance(path[0], str) else None

    @property
    def edge_services(self) -> set[str]:
        return {s["id"] for s in self.context.get("services", []) if s.get("edge_path")}

    def known_services(self) -> set[str]:
        return {s["id"] for s in self.context.get("services", [])}

    def evidence_ids(self) -> set[str]:
        ids: set[str] = set()
        for coll in (self.metrics, self.logs, self.spans, self.changes):
            ids.update(x.id for x in coll)
        return ids
