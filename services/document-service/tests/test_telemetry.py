"""The service reports how much database work each request cost."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from prometheus_client.parser import text_string_to_metric_families

from app.main import app
from app.middleware import request_log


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


@pytest.mark.asyncio
async def test_request_log_failure_is_counted_as_http_500(
    client: AsyncClient, owner_id: uuid.UUID, monkeypatch: pytest.MonkeyPatch
):
    path = "/api/v1/documents/"

    def fail_capture(_body: str) -> str:
        raise RuntimeError("request log capture failed")

    async def error_count() -> float:
        response = await client.get("/metrics")
        assert response.status_code == 200
        return sum(
            sample.value
            for family in text_string_to_metric_families(response.text)
            for sample in family.samples
            if sample.name == "http_requests_total"
            and sample.labels == {"handler": path, "method": "GET", "status": "500"}
        )

    monkeypatch.setattr(request_log, "flag_active", lambda key: key == request_log.FLAG_REQUEST_LOG)
    monkeypatch.setattr(request_log, "redact_body", fail_capture)
    before = await error_count()
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as failing_client:
        response = await failing_client.get(path, params={"owner_id": str(owner_id)})

    assert response.status_code == 500
    assert await error_count() == before + 1
