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
