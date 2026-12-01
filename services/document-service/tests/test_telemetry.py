"""The service reports how much database work each request cost."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document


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
@pytest.mark.parametrize("path", ["/api/v1/documents", "/api/v1/documents/"])
async def test_list_query_count_is_constant(
    client: AsyncClient, db_session: AsyncSession, owner_id: uuid.UUID, path: str
):
    db_session.add_all(
        Document(owner_id=owner_id, title=f"Doc {i}", content="Body") for i in range(100)
    )
    await db_session.commit()

    for page, size, expected_items in [(1, 1, 1), (1, 20, 20), (1, 100, 100), (2, 100, 0)]:
        resp = await client.get(
            path, params={"owner_id": str(owner_id), "page": page, "size": size}
        )
        assert resp.status_code == 200
        assert resp.headers["X-DB-Queries"] == "2"
        payload = resp.json()
        assert payload["total"] == 100
        assert len(payload["items"]) == expected_items
        assert all(item["content"] == "Body" for item in payload["items"])


@pytest.mark.asyncio
async def test_list_invalid_page_size_skips_db(client: AsyncClient):
    resp = await client.get("/api/v1/documents", params={"size": 101})
    assert resp.status_code == 422
    assert resp.headers["X-DB-Queries"] == "0"


@pytest.mark.asyncio
async def test_metrics_expose_query_fanout(client: AsyncClient, owner_id: uuid.UUID):
    await client.get("/api/v1/documents/", params={"owner_id": str(owner_id)})
    resp = await client.get("/metrics")
    assert resp.status_code == 200
    assert "otterworks_db_queries_per_request_bucket" in resp.text
    assert 'handler="/api/v1/documents/"' in resp.text
    assert "http_request_duration_seconds_bucket" in resp.text
