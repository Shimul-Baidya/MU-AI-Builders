"""R13: own telemetry is off without a Collector, records when on, and never breaks the platform."""

from __future__ import annotations

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from adapters.telemetry.otel import OwnTelemetry


def test_off_without_an_endpoint(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    quiet = OwnTelemetry()
    assert quiet.status()["exporting"] is False
    quiet.request("GET", "/api/healthz", 200, 1.0)
    quiet.action_applied("roll_back")
    with quiet.span("x"):
        pass


def test_requests_and_actions_become_spans():
    sink = InMemorySpanExporter()
    on = OwnTelemetry(span_exporter=sink)
    on.request("POST", "/api/replays", 503, 12.0)
    on.action_applied("roll_back")
    names = [s.name for s in sink.get_finished_spans()]
    assert names == ["POST /api/replays", "action.applied"]
    assert sink.get_finished_spans()[0].status.status_code.name == "ERROR"
