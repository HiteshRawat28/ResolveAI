from __future__ import annotations

from threading import Lock

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

_provider: TracerProvider | None = None
_lock = Lock()


def configure_tracing(
    service_name: str,
    environment: str,
    *,
    endpoint: str | None = None,
    sample_ratio: float = 1.0,
    exporter: SpanExporter | None = None,
) -> TracerProvider:
    """Configure one process-wide OpenTelemetry provider.

    An OTLP HTTP exporter is enabled only when an endpoint is configured. With
    no exporter the SDK still creates valid trace/span identifiers for logs and
    propagation, while local development remains dependency-service free.
    """
    global _provider
    with _lock:
        if _provider is not None:
            if exporter is not None:
                _provider.add_span_processor(BatchSpanProcessor(exporter))
            return _provider
        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": service_name,
                    "deployment.environment": environment,
                }
            ),
            sampler=ParentBased(TraceIdRatioBased(sample_ratio)),
        )
        selected_exporter = exporter
        if selected_exporter is None and endpoint:
            selected_exporter = OTLPSpanExporter(endpoint=endpoint)
        if selected_exporter is not None:
            provider.add_span_processor(BatchSpanProcessor(selected_exporter))
        trace.set_tracer_provider(provider)
        _provider = provider
        return provider


def tracer(name: str):
    return trace.get_tracer(name)
