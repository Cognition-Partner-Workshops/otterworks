"""OpenTelemetry SDK setup for search-service (traces, metrics, logs over OTLP/HTTP protobuf)."""

from __future__ import annotations

import atexit
import logging
import os
from typing import TYPE_CHECKING

from opentelemetry import metrics, propagate, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.baggage.propagation import W3CBaggagePropagator
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor
from opentelemetry.instrumentation.urllib3 import URLLib3Instrumentor
from opentelemetry.propagators.composite import CompositePropagator
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

if TYPE_CHECKING:
    from flask import Flask

_initialized_pid: int | None = None
_tracer_provider: TracerProvider | None = None
_meter_provider: MeterProvider | None = None
_logger_provider: LoggerProvider | None = None
_http_requests_counter = None
_http_request_duration = None


def is_telemetry_enabled() -> bool:
    """Return True when OTLP export is enabled via environment variables."""
    if os.getenv("OTEL_SDK_DISABLED", "false").lower() == "true":
        return False
    return (
        os.getenv("OTEL_ENABLED", "false").lower() == "true"
        or bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))
    )


def _parse_resource_attributes(raw: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for pair in raw.split(","):
        if "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            attrs[k] = v
    return attrs


def _signal_endpoint(base: str, path: str) -> str:
    trimmed = base.rstrip("/")
    if trimmed.endswith(path):
        return trimmed
    return f"{trimmed}{path}"


def init_telemetry_providers(attach_log_handler: bool = False) -> bool:
    """Initialize OTel trace, metric, and log providers for the current PID (fork-safe)."""
    global _initialized_pid, _tracer_provider, _meter_provider, _logger_provider
    global _http_requests_counter, _http_request_duration

    if not is_telemetry_enabled():
        return False

    pid = os.getpid()
    if _initialized_pid == pid:
        return True

    env_attrs = _parse_resource_attributes(os.getenv("OTEL_RESOURCE_ATTRIBUTES", ""))
    service_name = os.getenv("OTEL_SERVICE_NAME", "search-service")
    service_namespace = env_attrs.get("service.namespace", "otterworks")
    deployment_env = env_attrs.get(
        "deployment.environment",
        os.getenv("DEPLOYMENT_ENVIRONMENT", "development"),
    )

    resource = Resource.create(
        {
            **env_attrs,
            "service.name": service_name,
            "service.namespace": service_namespace,
            "deployment.environment": deployment_env,
        }
    )

    base_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")

    # W3C Trace Context + Baggage propagation
    propagate.set_global_textmap(
        CompositePropagator(
            [TraceContextTextMapPropagator(), W3CBaggagePropagator()]
        )
    )

    # Traces (OTLP/HTTP protobuf)
    traces_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
        _signal_endpoint(base_endpoint, "/v1/traces"),
    )
    _tracer_provider = TracerProvider(resource=resource)
    _tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=traces_endpoint))
    )
    trace.set_tracer_provider(_tracer_provider)

    # Metrics (OTLP/HTTP protobuf)
    metrics_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
        _signal_endpoint(base_endpoint, "/v1/metrics"),
    )
    export_interval_ms = int(os.getenv("OTEL_METRIC_EXPORT_INTERVAL", "15000"))
    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=metrics_endpoint),
        export_interval_millis=export_interval_ms,
    )
    _meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(_meter_provider)

    meter = metrics.get_meter("search-service")
    _http_requests_counter = meter.create_counter(
        name="http.server.requests",
        description="Total HTTP requests handled by search-service",
        unit="1",
    )
    _http_request_duration = meter.create_histogram(
        name="http.server.request.duration",
        description="Duration of HTTP server requests in seconds",
        unit="s",
    )

    # Logs (OTLP/HTTP protobuf via stdlib logging bridge; stdout format unchanged)
    logs_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
        _signal_endpoint(base_endpoint, "/v1/logs"),
    )
    _logger_provider = LoggerProvider(resource=resource)
    _logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=logs_endpoint))
    )
    set_logger_provider(_logger_provider)

    if attach_log_handler:
        attach_otel_log_handler()

    # Outbound HTTP instrumentation (MeiliSearch / AWS SDK)
    RequestsInstrumentor().instrument()
    URLLib3Instrumentor().instrument()

    atexit.register(shutdown_telemetry)
    _initialized_pid = pid
    return True


def attach_otel_log_handler() -> None:
    """Attach the OTel LoggingHandler after logging.basicConfig has configured stdout."""
    if _logger_provider is None:
        return
    log_level = getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
    root_logger = logging.getLogger()
    if not any(isinstance(h, LoggingHandler) for h in root_logger.handlers):
        root_logger.addHandler(
            LoggingHandler(level=log_level, logger_provider=_logger_provider)
        )


def instrument_flask_app(app: Flask) -> None:
    """Initialize OTel providers (if needed) and instrument the Flask app."""
    if not init_telemetry_providers(attach_log_handler=True):
        return
    attach_otel_log_handler()
    FlaskInstrumentor().instrument_app(app, excluded_urls="/metrics")


def record_http_metrics(method: str, endpoint: str, status_code: int, elapsed_seconds: float) -> None:
    """Record HTTP request metrics to OTel MeterProvider (legacy /metrics untouched)."""
    if _http_requests_counter is not None:
        _http_requests_counter.add(
            1,
            {
                "http.request.method": method,
                "http.route": endpoint,
                "http.response.status_code": status_code,
            },
        )
    if _http_request_duration is not None:
        _http_request_duration.record(
            elapsed_seconds,
            {
                "http.request.method": method,
                "http.route": endpoint,
                "http.response.status_code": status_code,
            },
        )


def shutdown_telemetry() -> None:
    """Flush and shut down OTel providers cleanly."""
    global _initialized_pid, _tracer_provider, _meter_provider, _logger_provider
    if _tracer_provider is not None:
        _tracer_provider.shutdown()
        _tracer_provider = None
    if _meter_provider is not None:
        _meter_provider.shutdown()
        _meter_provider = None
    if _logger_provider is not None:
        _logger_provider.shutdown()
        _logger_provider = None
    _initialized_pid = None
