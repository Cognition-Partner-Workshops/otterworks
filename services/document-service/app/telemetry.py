"""Prometheus metrics and OpenTelemetry tracing for the document service."""

from __future__ import annotations

import contextlib
import contextvars
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit

import structlog
from fastapi import FastAPI, Request, Response
from prometheus_client import Counter, Gauge, Histogram
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import settings

logger = structlog.get_logger()

SERVICE = "document-service"

LATENCY_BUCKETS = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    0.75,
    1.0,
    1.5,
    2.0,
    2.5,
    3.0,
    4.0,
    5.0,
    7.5,
    10.0,
)

DB_QUERIES_TOTAL = Counter(
    "otterworks_db_queries_total",
    "SQL statements executed by the service.",
    ["service"],
)
DB_QUERIES_PER_REQUEST = Histogram(
    "otterworks_db_queries_per_request",
    "SQL statements executed while serving one HTTP request.",
    ["service", "handler"],
    buckets=(1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233),
)
DB_QUERY_SECONDS = Histogram(
    "otterworks_db_query_duration_seconds",
    "Wall time of individual SQL statements.",
    ["service"],
    buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
)
PROCESS_RSS_BYTES = Gauge(
    "otterworks_process_resident_memory_bytes",
    "Resident set size of the service process.",
    ["service"],
)
RENDER_CACHE_ENTRIES = Gauge(
    "otterworks_render_cache_entries",
    "Entries held by the in-process rendered-document cache.",
    ["service"],
)
REQUEST_LOG_BYTES = Gauge(
    "otterworks_request_log_bytes",
    "Bytes currently occupied by the per-request debug log directory.",
    ["service"],
)
REQUEST_LOG_CAPACITY_BYTES = Gauge(
    "otterworks_request_log_capacity_bytes",
    "Capacity of the volume backing the per-request debug log directory.",
    ["service"],
)
ROLLUP_RUNS_TOTAL = Counter(
    "otterworks_rollup_runs_total",
    "Executions of the scheduled document-stats rollup job.",
    ["service", "outcome"],
)
ROLLUP_DUPLICATE_WINDOWS = Gauge(
    "otterworks_rollup_duplicate_windows",
    "Rollup windows in the last hour that were computed more than once.",
    ["service"],
)

PROCESS_MEMORY_LIMIT_BYTES = Gauge(
    "otterworks_process_memory_limit_bytes",
    "Memory limit of the cgroup the service runs in (0 when unlimited).",
    ["service"],
)

# The counter lives in a list so the endpoint task, which runs in a copy of the
# middleware's context, increments the same object the middleware reads.
_request_queries: contextvars.ContextVar[list[int] | None] = contextvars.ContextVar(
    "request_queries", default=None
)


def _read_rss_bytes() -> int:
    try:
        with open("/proc/self/statm") as fh:
            pages = int(fh.read().split()[1])
        return pages * 4096
    except (OSError, ValueError, IndexError):
        return 0


def _read_memory_limit_bytes() -> int:
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(path) as fh:
                raw = fh.read().strip()
        except OSError:
            continue
        if raw.isdigit() and int(raw) < 1 << 60:
            return int(raw)
        return 0
    return 0


def instrument_sql() -> None:
    """Count and time every SQL statement, attributing it to the active request."""

    @event.listens_for(Engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        conn.info.setdefault("query_start", []).append(time.perf_counter())

    @event.listens_for(Engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        starts = conn.info.get("query_start") or []
        if starts:
            DB_QUERY_SECONDS.labels(SERVICE).observe(time.perf_counter() - starts.pop())
        DB_QUERIES_TOTAL.labels(SERVICE).inc()
        counter = _request_queries.get()
        if counter is not None:
            counter[0] += 1


def _handler_label(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return str(path)
    return request.url.path


def instrument_app(app: FastAPI) -> None:
    """Expose HTTP RED metrics plus per-request query fan-out."""
    Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=False,
        excluded_handlers=["/health", "/metrics", "/ready"],
        should_instrument_requests_inprogress=True,
        inprogress_labels=True,
    ).add(
        _default_metrics(),
    ).instrument(app)

    @app.middleware("http")
    async def _count_queries(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        counter = [0]
        token = _request_queries.set(counter)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            _request_queries.reset(token)
        queries = counter[0]
        if request.url.path not in ("/health", "/metrics", "/ready"):
            DB_QUERIES_PER_REQUEST.labels(SERVICE, _handler_label(request)).observe(queries)
            response.headers["X-DB-Queries"] = str(queries)
            response.headers["X-Request-Duration-Ms"] = (
                f"{(time.perf_counter() - started) * 1000:.1f}"
            )
        PROCESS_RSS_BYTES.labels(SERVICE).set(_read_rss_bytes())
        PROCESS_MEMORY_LIMIT_BYTES.labels(SERVICE).set(_read_memory_limit_bytes())
        return response


def _default_metrics():  # noqa: ANN202
    from prometheus_fastapi_instrumentator import metrics

    return metrics.default(
        should_only_respect_2xx_for_highr=False,
        latency_highr_buckets=LATENCY_BUCKETS,
        latency_lowr_buckets=LATENCY_BUCKETS,
    )


_otel_bridge_handler: logging.Handler | None = None
_otel_bridge_error_logged: bool = False
_tracer_provider: Any = None
_meter_provider: Any = None
_logger_provider: Any = None

OTEL_LOG_BRIDGE_ERRORS = Counter(
    "otterworks_otel_log_bridge_errors_total",
    "Errors while mirroring structlog events to the OTLP log exporter",
    ["service"],
)

_LEVEL_MAP = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "warn": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
}


def otel_log_bridge(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Non-mutating structlog processor that mirrors logs to OTLP with trace_id/span_id."""
    global _otel_bridge_error_logged
    handler = _otel_bridge_handler
    if handler is None:
        return event_dict
    try:
        level_name = str(event_dict.get("level", "info")).lower()
        level = _LEVEL_MAP.get(level_name, logging.INFO)
        message = str(event_dict.get("event", ""))
        record = logging.LogRecord(
            name="otterworks.document_service.otel_bridge",
            level=level,
            pathname="",
            lineno=0,
            msg=message,
            args=(),
            exc_info=None,
        )
        for k, v in event_dict.items():
            if k not in ("event", "level", "timestamp"):
                setattr(record, f"log.{k}", str(v))
        handler.emit(record)
    except Exception as exc:
        OTEL_LOG_BRIDGE_ERRORS.labels(service=SERVICE).inc()
        if not _otel_bridge_error_logged:
            _otel_bridge_error_logged = True
            sys.stderr.write(f"otel_log_bridge error (further errors counted only): {exc!r}\n")
    return event_dict


def _signal_endpoint(signal_env: str, base_endpoint: str, suffix: str) -> str:
    explicit = os.environ.get(signal_env, "").strip()
    if explicit:
        return explicit
    base = base_endpoint.rstrip("/")
    if base.endswith(suffix):
        return base
    return f"{base}{suffix}"


_REDACTED = "[redacted]"

_SENSITIVE_QUERY_PARAMS = frozenset(
    {
        "token",
        "share_token",
        "access_token",
        "refresh_token",
        "id_token",
        "api_key",
        "apikey",
        "secret",
        "signature",
        "sig",
        "key",
        "password",
        "passwd",
        "auth",
        "authorization",
        "code",
    }
)

_URL_ATTRIBUTE_KEYS = frozenset(
    {
        "url.full",
        "http.url",
        "url.path",
        "http.target",
        "http.route",
        "url.query",
    }
)


def redact_path(path: str) -> str:
    """Replace the token segment immediately following a share route segment."""
    if not path:
        return path
    parts = path.split("/")
    for i in range(len(parts) - 1):
        if parts[i].lower() in ("shared", "share") and parts[i + 1]:
            parts[i + 1] = _REDACTED
    return "/".join(parts)


def redact_query(raw_query: str) -> str:
    """Replace values of sensitive query parameters with [redacted]."""
    if not raw_query:
        return raw_query
    pairs = raw_query.split("&")
    changed = False
    for i, pair in enumerate(pairs):
        if not pair:
            continue
        key, _, _ = pair.partition("=")
        if unquote(key).lower() in _SENSITIVE_QUERY_PARAMS:
            pairs[i] = f"{key}={_REDACTED}"
            changed = True
    return "&".join(pairs) if changed else raw_query


def redact_url(raw: str) -> str:
    """Redact share-token path segments and sensitive query params from a URL or target."""
    if not raw:
        return raw
    if "://" in raw:
        parsed = urlsplit(raw)
        netloc = parsed.netloc.rsplit("@", 1)[-1]
        return urlunsplit(
            (
                parsed.scheme,
                netloc,
                redact_path(parsed.path),
                redact_query(parsed.query),
                parsed.fragment,
            )
        )
    path_part, sep, query_part = raw.partition("?")
    redacted_path = redact_path(path_part)
    if not sep:
        return redacted_path
    return f"{redacted_path}?{redact_query(query_part)}"


def _redact_span_name(name: str) -> str:
    if "/" not in name and "?" not in name:
        return name
    tokens = name.split(" ")
    return " ".join(
        redact_url(tok) if ("/" in tok or "?" in tok) else tok for tok in tokens
    )


class UvicornAccessRedactingFilter(logging.Filter):
    """Redact share tokens and sensitive query params from uvicorn.access log lines."""

    def filter(self, record: logging.LogRecord) -> bool:
        if (
            isinstance(record.args, tuple)
            and len(record.args) >= 3
            and isinstance(record.args[2], str)
        ):
            args = list(record.args)
            args[2] = redact_url(args[2])
            record.args = tuple(args)
        elif not record.args and isinstance(record.msg, str):
            record.msg = _redact_span_name(record.msg)
        return True


def install_access_log_redaction() -> None:
    """Attach share-token redaction to uvicorn.access (idempotent across fileConfig)."""
    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, UvicornAccessRedactingFilter) for f in access_logger.filters):
        access_logger.addFilter(UvicornAccessRedactingFilter())


def build_redacting_span_exporter(inner: Any) -> Any:
    """Wrap a SpanExporter to redact share tokens and secret query params before export."""
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export import SpanExporter

    class _RedactingSpanExporter(SpanExporter):
        def export(self, spans: Sequence[ReadableSpan]) -> Any:
            sanitized: list[ReadableSpan] = []
            for span in spans:
                attrs = dict(span.attributes or {})
                for key, val in list(attrs.items()):
                    if not isinstance(val, str):
                        continue
                    if key == "url.query":
                        attrs[key] = redact_query(val)
                    elif key in _URL_ATTRIBUTE_KEYS:
                        attrs[key] = redact_url(val)
                sanitized.append(
                    ReadableSpan(
                        name=_redact_span_name(span.name),
                        context=span.context,
                        parent=span.parent,
                        resource=span.resource,
                        attributes=attrs,
                        events=span.events,
                        links=span.links,
                        kind=span.kind,
                        status=span.status,
                        start_time=span.start_time,
                        end_time=span.end_time,
                        instrumentation_scope=span.instrumentation_scope,
                    )
                )
            return inner.export(sanitized)

        def shutdown(self) -> None:
            inner.shutdown()

        def force_flush(self, timeout_millis: int = 30000) -> bool:
            return inner.force_flush(timeout_millis)

    return _RedactingSpanExporter()


def _otel_enabled() -> bool:
    if os.environ.get("OTEL_SDK_DISABLED", "").lower() == "true":
        return False
    return settings.otel_enabled or bool(
        os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "").strip()
        or os.environ.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT", "").strip()
        or os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "").strip()
    )


def _otel_logs_enabled() -> bool:
    """Require explicit opt-in for OTLP log export so default Compose collectors without a logs
    pipeline do not receive 404ing /v1/logs batches."""
    if os.environ.get("OTEL_SDK_DISABLED", "").lower() == "true":
        return False
    exporter = os.environ.get("OTEL_LOGS_EXPORTER", "").strip().lower()
    if exporter == "none":
        return False
    return exporter == "otlp" or bool(
        os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "").strip()
    )


def setup_tracing(app: FastAPI, engine: AsyncEngine) -> None:
    """Ship traces, metrics, and logs to the OTLP collector when telemetry is enabled."""
    global _otel_bridge_handler, _otel_bridge_error_logged
    global _tracer_provider, _meter_provider, _logger_provider

    from opentelemetry import propagate
    from opentelemetry.baggage.propagation import W3CBaggagePropagator
    from opentelemetry.propagators.composite import CompositePropagator
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

    propagate.set_global_textmap(
        CompositePropagator([TraceContextTextMapPropagator(), W3CBaggagePropagator()])
    )

    if not _otel_enabled():
        return
    try:
        from opentelemetry import _logs, metrics, trace
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        base_endpoint = os.environ.get(
            "OTEL_EXPORTER_OTLP_ENDPOINT", settings.otel_exporter_otlp_endpoint
        ).rstrip("/")
        traces_endpoint = _signal_endpoint(
            "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", base_endpoint, "/v1/traces"
        )
        metrics_endpoint = _signal_endpoint(
            "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT", base_endpoint, "/v1/metrics"
        )
        logs_endpoint = _signal_endpoint(
            "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", base_endpoint, "/v1/logs"
        )

        resource = Resource.create(
            {
                SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME", settings.app_name),
                "service.version": settings.app_version,
                "service.namespace": "otterworks",
                "deployment.environment": "clickhouse",
            }
        )

        tracer_provider = TracerProvider(resource=resource)
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                build_redacting_span_exporter(OTLPSpanExporter(endpoint=traces_endpoint))
            )
        )
        trace.set_tracer_provider(tracer_provider)
        _tracer_provider = tracer_provider

        metric_reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=metrics_endpoint)
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
        metrics.set_meter_provider(meter_provider)
        _meter_provider = meter_provider

        if _otel_logs_enabled():
            logger_provider = LoggerProvider(resource=resource)
            logger_provider.add_log_record_processor(
                BatchLogRecordProcessor(OTLPLogExporter(endpoint=logs_endpoint))
            )
            _logs.set_logger_provider(logger_provider)
            _logger_provider = logger_provider
            _otel_bridge_error_logged = False
            _otel_bridge_handler = LoggingHandler(
                level=logging.NOTSET, logger_provider=logger_provider
            )

        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls="health,metrics,ready",
            tracer_provider=tracer_provider,
            meter_provider=meter_provider,
        )
        SQLAlchemyInstrumentor().instrument(
            engine=engine.sync_engine, tracer_provider=tracer_provider, enable_commenter=False
        )
        logger.info("opentelemetry_instrumented", endpoint=traces_endpoint)
    except Exception:
        logger.exception("opentelemetry_setup_failed")


def shutdown_telemetry() -> None:
    """Flush and shut down OpenTelemetry providers."""
    global _otel_bridge_handler, _tracer_provider, _meter_provider, _logger_provider
    _otel_bridge_handler = None
    for provider in (_tracer_provider, _meter_provider, _logger_provider):
        if provider is not None:
            with contextlib.suppress(Exception):
                provider.shutdown()
    _tracer_provider = None
    _meter_provider = None
    _logger_provider = None
