"""The service reports how much database work each request cost."""

import uuid

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_list_reports_query_count(client: AsyncClient, owner_id: uuid.UUID):
    for i in range(3):
        await client.post(
            "/api/v1/documents/",
            json={"title": f"Doc {i}", "content": "", "owner_id": str(owner_id)},
        )
    resp = await client.get("/api/v1/documents/", params={"owner_id": str(owner_id)})
    assert resp.status_code == 200
    assert int(resp.headers["X-DB-Queries"]) >= 2


@pytest.mark.asyncio
async def test_metrics_expose_query_fanout(client: AsyncClient, owner_id: uuid.UUID):
    await client.get("/api/v1/documents/", params={"owner_id": str(owner_id)})
    resp = await client.get("/metrics")
    assert resp.status_code == 200
    assert "otterworks_db_queries_per_request_bucket" in resp.text
    assert 'handler="/api/v1/documents/"' in resp.text
    assert "http_request_duration_seconds_bucket" in resp.text


def test_otel_log_bridge_preserves_event_dict():
    from app.telemetry import otel_log_bridge

    original = {
        "event": "document_created",
        "level": "info",
        "timestamp": "2026-12-10T21:00:00Z",
        "document_id": "abc-123",
    }
    snapshot = dict(original)
    result = otel_log_bridge(None, "info", original)
    assert result == snapshot


@pytest.mark.asyncio
async def test_share_request_redacts_tokens_in_fastapi_spans():
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from app.telemetry import build_redacting_span_exporter

    query_token = "share-query-secret-998877"
    path_token = "share-path-secret-554433"
    api_key = "secret-apikey-112233"

    test_app = FastAPI()

    @test_app.get("/api/v1/documents/shared")
    async def shared_query(document_id: str, token: str):
        return {"document_id": document_id, "got_token": token == query_token}

    @test_app.get("/api/v1/documents/shared/{share_token}")
    async def shared_path(share_token: str, api_key: str = ""):
        return {"got_path": share_token == path_token, "got_key": bool(api_key)}

    mem_exporter = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(build_redacting_span_exporter(mem_exporter)))
    FastAPIInstrumentor.instrument_app(test_app, tracer_provider=tp)

    try:
        async with AsyncClient(
            transport=ASGITransport(app=test_app), base_url="http://testserver"
        ) as ac:
            r1 = await ac.get(
                "/api/v1/documents/shared",
                params={"document_id": "doc-42", "token": query_token},
            )
            assert r1.status_code == 200
            assert r1.json()["got_token"] is True

            r2 = await ac.get(
                f"/api/v1/documents/shared/{path_token}",
                params={"api_key": api_key},
            )
            assert r2.status_code == 200
            assert r2.json()["got_path"] is True
            assert r2.json()["got_key"] is True
    finally:
        FastAPIInstrumentor.uninstrument_app(test_app)
        tp.shutdown()

    spans = mem_exporter.get_finished_spans()
    assert len(spans) >= 2
    secrets = (query_token, path_token, api_key)
    saw_redacted_url = False
    for sp in spans:
        for secret in secrets:
            assert secret not in sp.name, f"span name leaked secret: {sp.name}"
        for k, v in (sp.attributes or {}).items():
            sval = str(v)
            for secret in secrets:
                assert secret not in sval, f"span {sp.name} attr {k} leaked secret: {sval}"
            if (
                k in ("http.url", "url.full", "http.target", "url.path", "url.query")
                and "[redacted]" in sval
            ):
                saw_redacted_url = True
    assert saw_redacted_url, "expected redacted placeholder in exported span URL attributes"


def test_otel_logs_enabled_requires_explicit_opt_in(monkeypatch: pytest.MonkeyPatch):
    from app.telemetry import _otel_logs_enabled

    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    monkeypatch.delenv("OTEL_LOGS_EXPORTER", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", raising=False)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4318")

    # Default Compose only sets OTEL_EXPORTER_OTLP_ENDPOINT — logs stay off.
    assert _otel_logs_enabled() is False

    # Tenant overlay opts in via OTEL_LOGS_EXPORTER=otlp.
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "otlp")
    assert _otel_logs_enabled() is True

    # Explicit none disables even if logs endpoint is set.
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "http://collector:4318/v1/logs")
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "none")
    assert _otel_logs_enabled() is False

    # Explicit logs endpoint enables when OTEL_LOGS_EXPORTER is unset.
    monkeypatch.delenv("OTEL_LOGS_EXPORTER", raising=False)
    assert _otel_logs_enabled() is True


def test_structlog_info_reaches_in_memory_otel_exporter_with_trace_after_alembic_fileconfig(
    monkeypatch: pytest.MonkeyPatch,
):
    import logging
    from logging.config import fileConfig
    from pathlib import Path

    import structlog
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import InMemoryLogExporter, SimpleLogRecordProcessor
    from opentelemetry.sdk.trace import TracerProvider

    from app import telemetry

    log_exporter = InMemoryLogExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    handler = LoggingHandler(level=logging.NOTSET, logger_provider=logger_provider)
    monkeypatch.setattr(telemetry, "_otel_bridge_handler", handler)

    # Simulate Alembic startup migration calling fileConfig with default disable_existing_loggers.
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    fileConfig(str(alembic_ini))

    tp = TracerProvider()
    tracer = tp.get_tracer("test")

    bound_logger = structlog.wrap_logger(
        structlog.PrintLogger(),
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            telemetry.otel_log_bridge,
            structlog.processors.JSONRenderer(),
        ],
    )

    try:
        with tracer.start_as_current_span("POST /api/v1/documents/") as span:
            span_ctx = span.get_span_context()
            bound_logger.info("document_created", document_id="doc-otel-42")
    finally:
        logger_provider.shutdown()
        tp.shutdown()

    finished = log_exporter.get_finished_logs()
    assert len(finished) == 1
    rec = finished[0].log_record
    assert rec.body == "document_created"
    assert rec.severity_text == "INFO"
    assert rec.trace_id == span_ctx.trace_id and rec.trace_id != 0
    assert rec.span_id == span_ctx.span_id and rec.span_id != 0
    assert (rec.attributes or {}).get("log.document_id") == "doc-otel-42"


def test_otel_log_bridge_counts_and_logs_error_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    from app import telemetry

    class _FailingHandler:
        def emit(self, _record):
            raise RuntimeError("boom")

    monkeypatch.setattr(telemetry, "_otel_bridge_handler", _FailingHandler())
    monkeypatch.setattr(telemetry, "_otel_bridge_error_logged", False)

    before = telemetry.OTEL_LOG_BRIDGE_ERRORS.labels(service=telemetry.SERVICE)._value.get()
    telemetry.otel_log_bridge(None, "info", {"event": "a", "level": "info"})
    telemetry.otel_log_bridge(None, "info", {"event": "b", "level": "info"})
    after = telemetry.OTEL_LOG_BRIDGE_ERRORS.labels(service=telemetry.SERVICE)._value.get()

    assert after - before == 2
    err_lines = [line for line in capsys.readouterr().err.splitlines() if "otel_log_bridge" in line]
    assert len(err_lines) == 1


@pytest.mark.asyncio
async def test_uvicorn_access_log_redacts_share_token_after_upgrade_to_head(
    monkeypatch: pytest.MonkeyPatch,
):
    import io
    import logging
    from logging.config import fileConfig

    import uvicorn.logging
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import telemetry
    from app.db import migrate

    # Simulate Alembic env.py calling fileConfig(..., disable_existing_loggers=False) during boot.
    monkeypatch.setattr(
        migrate.command,
        "upgrade",
        lambda cfg, _rev: fileConfig(cfg.config_file_name, disable_existing_loggers=False),
    )

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        await migrate.upgrade_to_head(engine)
    finally:
        await engine.dispose()

    telemetry.install_access_log_redaction()

    access_logger = logging.getLogger("uvicorn.access")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        uvicorn.logging.AccessFormatter(
            fmt='%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
            use_colors=False,
        )
    )
    access_logger.setLevel(logging.INFO)
    access_logger.addHandler(handler)
    try:
        secret = "share-secret-token-987654"
        access_logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:54321",
            "GET",
            f"/api/v1/documents/doc-123/shared?token={secret}",
            "1.1",
            200,
        )
        access_logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:54321",
            "GET",
            f"/api/v1/documents/shared?document_id=doc-123&token={secret}",
            "1.1",
            200,
        )
    finally:
        access_logger.removeHandler(handler)

    output = stream.getvalue()
    assert secret not in output
    expected_1 = (
        '127.0.0.1:54321 - "GET /api/v1/documents/doc-123/shared?token=[redacted] HTTP/1.1" 200'
    )
    expected_2 = (
        '127.0.0.1:54321 - '
        '"GET /api/v1/documents/shared?document_id=doc-123&token=[redacted] HTTP/1.1" 200'
    )
    assert expected_1 in output
    assert expected_2 in output
