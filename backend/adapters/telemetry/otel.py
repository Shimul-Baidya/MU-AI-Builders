"""The platform's own telemetry (R13): OTLP to the Collector named in OTEL_EXPORTER_OTLP_ENDPOINT.

Off when that variable is unset. Telemetry must never take the platform down: any set-up or
recording problem turns into "not exporting", visible in /api/platform/status.
OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES name the instance.
"""

from __future__ import annotations

import os
from contextlib import contextmanager


class OwnTelemetry:
    def __init__(self, span_exporter=None, metric_reader=None) -> None:
        self.endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        self.tracer = self.requests = self.latency = self.actions = None
        self.error: str | None = None
        if not (self.endpoint or span_exporter):
            return
        try:
            from opentelemetry.sdk.metrics import MeterProvider
            from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

            if span_exporter is None:
                from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

                processor = BatchSpanProcessor(OTLPSpanExporter())
                metric_reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=5000)
            else:
                processor = SimpleSpanProcessor(span_exporter)
            resource = Resource.create({})
            traces = TracerProvider(resource=resource)
            traces.add_span_processor(processor)
            self.tracer = traces.get_tracer("cha-bagan")
            meter = MeterProvider(resource=resource, metric_readers=[metric_reader] if metric_reader else [])
            m = meter.get_meter("cha-bagan")
            self.requests = m.create_counter("chabagan_http_requests", description="API requests by status")
            self.latency = m.create_histogram("chabagan_http_duration", unit="ms")
            self.actions = m.create_counter("chabagan_actions_applied", description="remediations applied")
        except Exception as exc:  # noqa: BLE001 - own telemetry is never allowed to break the platform
            self.error = f"{type(exc).__name__}: {exc}"[:200]
            self.tracer = None

    @property
    def enabled(self) -> bool:
        return self.tracer is not None

    def status(self) -> dict:
        return {"exporting": self.enabled, "endpoint": self.endpoint, "error": self.error}

    @contextmanager
    def span(self, name: str, **attributes):
        if not self.enabled:
            yield
            return
        with self.tracer.start_as_current_span(name, attributes=attributes):
            yield

    def request(self, method: str, route: str, status: int, milliseconds: float) -> None:
        if not self.enabled:
            return
        labels = {"method": method, "route": route, "status": str(status)}
        self.requests.add(1, labels)
        self.latency.record(milliseconds, labels)
        with self.tracer.start_as_current_span(f"{method} {route}", attributes=labels) as span:
            if status >= 500:
                from opentelemetry.trace import Status, StatusCode

                span.set_status(Status(StatusCode.ERROR))

    def action_applied(self, action: str) -> None:
        if not self.enabled:
            return
        self.actions.add(1, {"action": action})
        with self.tracer.start_as_current_span("action.applied", attributes={"action": action}):
            pass
