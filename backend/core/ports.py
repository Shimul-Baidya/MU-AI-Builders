"""Ports owned by the core (Section 19, hexagonal architecture). Adapters implement them.

Driven: MetricsQuery, LogQuery, TraceQuery, ChangeEvent, Remediation, Reasoning, Notification,
AuditStore, Clock. Driving: IncidentCommand (the API and UI). Only the ports the current build
uses carry full signatures; the rest are declared so the boundary is visible from day one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from core.model import Bundle


class TelemetrySource(Protocol):
    """Loads one observed window (fixtures today; live Prometheus/Loki/Tempo later)."""

    def load(self, ref: str, reading: str) -> tuple[Bundle, bytes]: ...


class Reasoning(Protocol):
    """Explains evidence: failure-mode reading, commit intent, narrative with unknowns.

    Output is advisory. Policy (safety chain, autonomy, lifecycle) never depends on it.
    """

    name: str

    def explain(self, facts: dict[str, Any]) -> dict[str, Any]: ...


class AuditStore(Protocol):
    def append(self, stream_id: str, type_: str, payload: dict, actor: str, role: str) -> int: ...

    def stream(self, stream_id: str) -> list[dict]: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class MetricsQuery(Protocol):
    name: str

    def query(self, expression: str) -> dict[str, Any]:
        """{adapter, ok, query, series: [{labels, value}], error}. Never raises: a failed backend is a gap."""
        ...


class LogQuery(Protocol):
    name: str

    def query(self, expression: str, start: datetime, end: datetime, limit: int = 100) -> dict[str, Any]:
        """{adapter, ok, query, lines: [{ts_ns, labels, line, untrusted}], error}."""
        ...


class TraceQuery(Protocol):
    name: str

    def search(self, start: datetime, end: datetime, limit: int = 20) -> dict[str, Any]:
        """{adapter, ok, traces: [{trace_id, service, name, duration_ms}], error}."""
        ...


class ChangeEventSource(Protocol):
    name: str

    def recent(self, start: datetime, end: datetime, limit: int = 20) -> dict[str, Any]:
        """{adapter, ok, changes: [{commit_sha, author, committed_at, message, files, untrusted}], error}."""
        ...


class Remediation(Protocol): ...


class Notification(Protocol):
    name: str

    def send(self, notice: dict) -> None:
        """Best effort: never raises."""
        ...


class IncidentCommand(Protocol): ...
