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


class MetricsQuery(Protocol): ...


class LogQuery(Protocol): ...


class TraceQuery(Protocol): ...


class ChangeEventSource(Protocol): ...


class Remediation(Protocol): ...


class Notification(Protocol): ...


class IncidentCommand(Protocol): ...
