"""Live query adapters (R7, R9, Section 19): Prometheus, Loki and Tempo over their HTTP APIs.

Selected per port in config/adapters.yaml. They answer evidence queries; the incident pipeline
still analyses the replayed window. A backend that cannot answer is reported as a gap, never as
"no problem".
"""

from __future__ import annotations

import os

import httpx

from adapters.live.loki import LokiLogs
from adapters.live.prometheus import PrometheusMetrics
from adapters.live.tempo import TempoTraces

PORTS = {
    "metrics_query": ("prometheus", PrometheusMetrics, "PROMETHEUS_URL", "http://localhost:9090"),
    "log_query": ("loki", LokiLogs, "LOKI_URL", "http://localhost:3100"),
    "trace_query": ("tempo", TempoTraces, "TEMPO_URL", "http://localhost:3200"),
}


def build(port: str, selected: str | None, settings: dict | None = None, client: httpx.Client | None = None):
    """The live adapter for a port, or None when the port is on fixtures. Unknown names are refused."""
    name, cls, env, default = PORTS[port]
    if selected in (None, "", "fixtures"):
        return None
    if selected != name:
        raise ValueError(f"{port}: unknown adapter {selected!r} (fixtures | {name})")
    live = settings or {}
    url = os.environ.get(env) or (live.get("urls") or {}).get(name) or default
    return cls(url, client or httpx.Client(timeout=float(live.get("timeout_seconds", 3))))
