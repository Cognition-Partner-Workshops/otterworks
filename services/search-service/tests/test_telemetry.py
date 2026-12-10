"""Unit tests for OpenTelemetry telemetry wiring in search-service."""

from __future__ import annotations

import logging
import os

from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import InMemoryLogExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.telemetry import is_telemetry_enabled


def test_telemetry_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    assert is_telemetry_enabled() is False


def test_telemetry_enabled_via_endpoint(monkeypatch):
    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://baseline-log-collector:4318")
    assert is_telemetry_enabled() is True


def test_telemetry_sdk_disabled_override(monkeypatch):
    monkeypatch.setenv("OTEL_ENABLED", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://baseline-log-collector:4318")
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    assert is_telemetry_enabled() is False


def test_otel_log_handler_preserves_trace_context():
    span_exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    tracer = tracer_provider.get_tracer("test")

    log_exporter = InMemoryLogExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))

    test_logger = logging.getLogger("search_service_otel_test")
    test_logger.setLevel(logging.INFO)
    handler = LoggingHandler(level=logging.INFO, logger_provider=logger_provider)
    test_logger.addHandler(handler)
    try:
        with tracer.start_as_current_span("search-test-span") as span:
            expected_trace_id = span.get_span_context().trace_id
            expected_span_id = span.get_span_context().span_id
            test_logger.info("search_query_executed")
    finally:
        test_logger.removeHandler(handler)

    exported = log_exporter.get_finished_logs()
    assert len(exported) == 1
    record = exported[0].log_record
    assert record.body == "search_query_executed"
    assert record.trace_id == expected_trace_id
    assert record.span_id == expected_span_id
