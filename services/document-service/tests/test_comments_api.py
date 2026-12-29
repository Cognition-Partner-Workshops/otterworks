"""Tests for comment API endpoints."""

import uuid

import jwt
import pytest
from httpx import AsyncClient

TEST_JWT_SECRET = "test-jwt-secret-for-comment-tests-pad"  # noqa: S105


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)


def _auth(user_id: uuid.UUID) -> dict[str, str]:
    token = jwt.encode({"user_id": str(user_id)}, TEST_JWT_SECRET, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


async def _create_doc(client: AsyncClient, owner_id: uuid.UUID) -> str:
    resp = await client.post(
        "/api/v1/documents/",
        json={"title": "Commented Doc", "content": ""},
        headers=_auth(owner_id),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _add(client: AsyncClient, doc_id: str, user_id: uuid.UUID, content: str):
    return await client.post(
        f"/api/v1/documents/{doc_id}/comments",
        json={"content": content},
        headers=_auth(user_id),
    )


@pytest.mark.asyncio
async def test_add_comment(client: AsyncClient, owner_id: uuid.UUID):
    doc_id = await _create_doc(client, owner_id)

    resp = await _add(client, doc_id, owner_id, "Great document!")
    assert resp.status_code == 201
    data = resp.json()
    assert data["content"] == "Great document!"
    assert data["author_id"] == str(owner_id)
    assert data["document_id"] == doc_id


@pytest.mark.asyncio
async def test_add_comment_ignores_body_author_id(
    client: AsyncClient, owner_id: uuid.UUID
):
    doc_id = await _create_doc(client, owner_id)

    resp = await client.post(
        f"/api/v1/documents/{doc_id}/comments",
        json={"author_id": str(uuid.uuid4()), "content": "Mine"},
        headers=_auth(owner_id),
    )
    assert resp.status_code == 201
    assert resp.json()["author_id"] == str(owner_id)


@pytest.mark.asyncio
async def test_add_comment_document_not_found(client: AsyncClient):
    resp = await _add(client, str(uuid.uuid4()), uuid.uuid4(), "Orphan comment")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_comments(client: AsyncClient, owner_id: uuid.UUID):
    doc_id = await _create_doc(client, owner_id)

    for i in range(3):
        await _add(client, doc_id, owner_id, f"Comment {i}")

    resp = await client.get(
        f"/api/v1/documents/{doc_id}/comments", headers=_auth(owner_id)
    )
    assert resp.status_code == 200
    assert len(resp.json()) == 3


@pytest.mark.asyncio
async def test_list_comments_document_not_found(client: AsyncClient):
    resp = await client.get(
        f"/api/v1/documents/{uuid.uuid4()}/comments", headers=_auth(uuid.uuid4())
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_comment(client: AsyncClient, owner_id: uuid.UUID):
    doc_id = await _create_doc(client, owner_id)
    comment_id = (await _add(client, doc_id, owner_id, "To delete")).json()["id"]

    resp = await client.delete(
        f"/api/v1/documents/{doc_id}/comments/{comment_id}", headers=_auth(owner_id)
    )
    assert resp.status_code == 204

    list_resp = await client.get(
        f"/api/v1/documents/{doc_id}/comments", headers=_auth(owner_id)
    )
    assert len(list_resp.json()) == 0


@pytest.mark.asyncio
async def test_delete_comment_not_found(client: AsyncClient, owner_id: uuid.UUID):
    doc_id = await _create_doc(client, owner_id)

    resp = await client.delete(
        f"/api/v1/documents/{doc_id}/comments/{uuid.uuid4()}", headers=_auth(owner_id)
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_comment_routes_require_authentication(
    client: AsyncClient, owner_id: uuid.UUID
):
    doc_id = await _create_doc(client, owner_id)
    comment_id = (await _add(client, doc_id, owner_id, "Private")).json()["id"]

    assert (await client.get(f"/api/v1/documents/{doc_id}/comments")).status_code == 401
    assert (
        await client.post(
            f"/api/v1/documents/{doc_id}/comments", json={"content": "anon"}
        )
    ).status_code == 401
    assert (
        await client.delete(f"/api/v1/documents/{doc_id}/comments/{comment_id}")
    ).status_code == 401


@pytest.mark.asyncio
async def test_other_user_cannot_access_comments(
    client: AsyncClient, owner_id: uuid.UUID
):
    other = uuid.uuid4()
    doc_id = await _create_doc(client, owner_id)
    comment_id = (await _add(client, doc_id, owner_id, "Private")).json()["id"]

    list_resp = await client.get(
        f"/api/v1/documents/{doc_id}/comments", headers=_auth(other)
    )
    assert list_resp.status_code == 403

    add_resp = await client.post(
        f"/api/v1/documents/{doc_id}/comments",
        json={"author_id": str(owner_id), "content": "Forged"},
        headers=_auth(other),
    )
    assert add_resp.status_code == 403

    del_resp = await client.delete(
        f"/api/v1/documents/{doc_id}/comments/{comment_id}", headers=_auth(other)
    )
    assert del_resp.status_code == 403
    missing_resp = await client.delete(
        f"/api/v1/documents/{doc_id}/comments/{uuid.uuid4()}", headers=_auth(other)
    )
    assert missing_resp.status_code == 403

    owner_view = await client.get(
        f"/api/v1/documents/{doc_id}/comments", headers=_auth(owner_id)
    )
    assert [c["content"] for c in owner_view.json()] == ["Private"]
