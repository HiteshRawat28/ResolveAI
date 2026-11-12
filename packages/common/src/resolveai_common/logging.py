import json
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import UUID, uuid4

from opentelemetry import trace
from opentelemetry.propagate import extract
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_context: ContextVar[str | None] = ContextVar("correlation_id", default=None)
structured_context: ContextVar[dict[str, object] | None] = ContextVar(
    "structured_log_context", default=None
)

STRUCTURED_FIELDS = (
    "method",
    "path",
    "status_code",
    "duration_ms",
    "correlation_id",
    "workflow_run_id",
    "incident_id",
    "agent_run_id",
    "agent_role",
    "tool_execution_id",
    "tool_name",
    "node",
    "outcome",
    "attempts",
    "retry_count",
    "input_tokens",
    "output_tokens",
    "estimated_cost_usd",
    "invariant_violation_count",
    "scenario_id",
)


class JsonFormatter(logging.Formatter):
    """Small JSON formatter with stable operational fields."""

    def __init__(self, service_name: str, environment: str) -> None:
        super().__init__()
        self.service_name = service_name
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "environment": self.environment,
            "event": record.getMessage(),
        }
        request_id = request_id_context.get()
        if request_id:
            payload["request_id"] = request_id
        correlation_id = correlation_id_context.get()
        if correlation_id:
            payload["correlation_id"] = correlation_id
        payload.update(structured_context.get() or {})
        span_context = trace.get_current_span().get_span_context()
        if span_context.is_valid:
            payload["trace_id"] = format(span_context.trace_id, "032x")
            payload["span_id"] = format(span_context.span_id, "016x")
        for field in STRUCTURED_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, separators=(",", ":"), default=str)


def configure_logging(service_name: str, environment: str, level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service_name, environment))

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)


def _valid_request_id(value: str | None) -> str:
    if value:
        try:
            return str(UUID(value))
        except ValueError:
            pass
    return str(uuid4())


@contextmanager
def log_context(**fields: object) -> Iterator[None]:
    sanitized = {key: value for key, value in fields.items() if value is not None}
    previous = structured_context.get() or {}
    context_token = structured_context.set({**previous, **sanitized})
    correlation_token = None
    if "correlation_id" in sanitized:
        correlation_token = correlation_id_context.set(str(sanitized["correlation_id"]))
    try:
        yield
    finally:
        structured_context.reset(context_token)
        if correlation_token is not None:
            correlation_id_context.reset(correlation_token)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = _valid_request_id(request.headers.get("x-request-id"))
        correlation_id = _valid_request_id(request.headers.get("x-correlation-id") or request_id)
        token = request_id_context.set(request_id)
        correlation_token = correlation_id_context.set(correlation_id)
        started = time.perf_counter()
        try:
            tracer = trace.get_tracer("resolveai.http")
            with tracer.start_as_current_span(
                f"{request.method} {request.url.path}",
                context=extract(request.headers),
                attributes={
                    "http.request.method": request.method,
                    "url.path": request.url.path,
                    "resolveai.correlation_id": correlation_id,
                },
            ) as span:
                response = await call_next(request)
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                span.set_attribute("http.response.status_code", response.status_code)
                span.set_attribute("resolveai.duration_ms", duration_ms)
                logging.getLogger("resolveai.http").info(
                    "http_request_completed",
                    extra={
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": response.status_code,
                        "duration_ms": duration_ms,
                    },
                )
                response.headers["x-request-id"] = request_id
                response.headers["x-correlation-id"] = correlation_id
                return response
        finally:
            request_id_context.reset(token)
            correlation_id_context.reset(correlation_token)
