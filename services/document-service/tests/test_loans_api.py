"""Tests for the loan processing API."""

import os
import uuid
from datetime import date, timedelta

import jwt
import pytest
from httpx import AsyncClient

TEST_JWT_SECRET = "test-jwt-secret-for-unit-tests-pad32"  # noqa: S105
os.environ.setdefault("JWT_SECRET", TEST_JWT_SECRET)

OFFICER = str(uuid.uuid4())
TOKEN = jwt.encode({"user_id": OFFICER}, TEST_JWT_SECRET, algorithm="HS256")
HEADERS = {"Authorization": f"Bearer {TOKEN}"}

AUTO = {
    "product": "auto",
    "applicant_name": "Dana Whitfield",
    "applicant_email": "dana.whitfield@example.com",
    "applicant_ssn": "123-45-6789",
    "annual_income": "84000",
    "credit_score": 712,
    "amount": "31850",
    "term_months": 72,
    "vehicle_vin": "1HGCV1F34PA012345",
    "vehicle_description": "2023 Honda Accord EX",
    "dealer_name": "Lakeside Honda",
}

MORTGAGE = {
    "product": "mortgage",
    "applicant_name": "Luis Ortega",
    "applicant_email": "luis.ortega@example.com",
    "applicant_ssn": "987-65-4321",
    "annual_income": "142000",
    "credit_score": 761,
    "amount": "412000",
    "term_months": 360,
    "property_address": "1184 Willow Bend Dr, Plano, TX 75093",
    "property_value": "515000",
}


async def _create(client: AsyncClient, body: dict) -> dict:
    resp = await client.post("/api/v1/loans/", json=body, headers=HEADERS)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _upload_all(client: AsyncClient, loan_id: str, skip: set[str] = frozenset()) -> None:
    detail = (await client.get(f"/api/v1/loans/{loan_id}")).json()
    for item in detail["checklist"]:
        if item["purpose"] in skip or item["status"] != "requested":
            continue
        resp = await client.post(
            f"/api/v1/loans/{loan_id}/documents",
            json={"purpose": item["purpose"], "filename": f"{item['purpose']}.pdf",
                  "document_date": (date.today() - timedelta(days=3)).isoformat()},
            headers=HEADERS,
        )
        assert resp.status_code == 201, resp.text


async def _verify_all(client: AsyncClient, loan_id: str) -> None:
    detail = (await client.get(f"/api/v1/loans/{loan_id}")).json()
    for doc in detail["documents"]:
        if doc["status"] == "received":
            resp = await client.post(
                f"/api/v1/loans/{loan_id}/documents/{doc['id']}/review",
                json={"decision": "verified"}, headers=HEADERS,
            )
            assert resp.status_code == 200, resp.text


async def _move(client: AsyncClient, loan_id: str, to: str):
    return await client.post(f"/api/v1/loans/{loan_id}/transition",
                             json={"to_status": to}, headers=HEADERS)


@pytest.mark.asyncio
async def test_create_auto_loan_opens_its_checklist(client: AsyncClient):
    loan = await _create(client, AUTO)
    assert loan["status"] == "documents_pending"
    assert loan["loan_number"].startswith("AL-")
    detail = (await client.get(f"/api/v1/loans/{loan['id']}")).json()
    purposes = {i["purpose"] for i in detail["checklist"]}
    assert {"vehicle_title", "insurance_binder", "pay_stub"} <= purposes
    assert all(i["status"] == "requested" for i in detail["checklist"])


@pytest.mark.asyncio
async def test_create_requires_collateral(client: AsyncClient):
    resp = await client.post("/api/v1/loans/", json={**AUTO, "vehicle_vin": None},
                             headers=HEADERS)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_requires_a_user(client: AsyncClient):
    resp = await client.post("/api/v1/loans/", json=AUTO)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_review_blocked_until_documents_arrive(client: AsyncClient):
    loan = await _create(client, AUTO)
    await _upload_all(client, loan["id"], skip={"insurance_binder"})
    resp = await _move(client, loan["id"], "in_review")
    assert resp.status_code == 409
    assert resp.json()["detail"]["blockers"] == ["insurance_binder not received"]


@pytest.mark.asyncio
async def test_auto_loan_end_to_end(client: AsyncClient):
    loan = await _create(client, AUTO)
    await _upload_all(client, loan["id"])
    assert (await _move(client, loan["id"], "in_review")).status_code == 200
    await _verify_all(client, loan["id"])
    for stage in ("conditionally_approved", "clear_to_close", "funded"):
        resp = await _move(client, loan["id"], stage)
        assert resp.status_code == 200, resp.text
    assert resp.json()["decided_at"] is not None
    events = (await client.get(f"/api/v1/loans/{loan['id']}/events")).json()
    stages = [e["to_status"] for e in events if e["kind"] == "stage"]
    assert stages[-1] == "funded"


@pytest.mark.asyncio
async def test_rejected_document_needs_a_note_and_can_be_resent(client: AsyncClient):
    loan = await _create(client, AUTO)
    await _upload_all(client, loan["id"])
    doc = (await client.get(f"/api/v1/loans/{loan['id']}")).json()["documents"][0]
    url = f"/api/v1/loans/{loan['id']}/documents/{doc['id']}/review"
    assert (await client.post(url, json={"decision": "rejected"},
                              headers=HEADERS)).status_code == 409
    resp = await client.post(url, json={"decision": "rejected", "note": "blurry scan"},
                             headers=HEADERS)
    assert resp.json()["status"] == "rejected"
    resent = await client.post(
        f"/api/v1/loans/{loan['id']}/documents",
        json={"purpose": doc["purpose"], "filename": "rescan.pdf"}, headers=HEADERS,
    )
    assert resent.json()["status"] == "received"
    assert resent.json()["id"] == doc["id"]


@pytest.mark.asyncio
async def test_mortgage_needs_disclosure_before_clear_to_close(client: AsyncClient):
    loan = await _create(client, MORTGAGE)
    await _upload_all(client, loan["id"], skip={"closing_disclosure"})
    assert (await _move(client, loan["id"], "in_review")).status_code == 200
    await _verify_all(client, loan["id"])
    assert (await _move(client, loan["id"], "conditionally_approved")).status_code == 200
    resp = await _move(client, loan["id"], "clear_to_close")
    assert resp.status_code == 409
    assert "closing_disclosure is requested" in resp.json()["detail"]["blockers"]

    await _upload_all(client, loan["id"])
    await _verify_all(client, loan["id"])
    closing = date.today() + timedelta(days=14)
    await client.put(
        f"/api/v1/loans/{loan['id']}/closing",
        json={"closing_date": closing.isoformat(),
              "disclosure_delivered_on": (closing - timedelta(days=7)).isoformat()},
        headers=HEADERS,
    )
    assert (await _move(client, loan["id"], "clear_to_close")).status_code == 200


@pytest.mark.asyncio
async def test_list_filters_by_product_and_status(client: AsyncClient):
    await _create(client, AUTO)
    await _create(client, AUTO)
    await _create(client, MORTGAGE)
    resp = await client.get("/api/v1/loans/", params={"product": "auto"})
    assert resp.json()["total"] == 2
    resp = await client.get("/api/v1/loans/", params={"status": "funded"})
    assert resp.json()["total"] == 0


@pytest.mark.asyncio
async def test_pipeline_counts_open_and_blocked_loans(client: AsyncClient):
    await _create(client, AUTO)
    await _create(client, MORTGAGE)
    data = (await client.get("/api/v1/loans/pipeline")).json()
    assert data["open_loans"] == 2
    assert data["blocked_loans"] == 2
    assert {s["product"] for s in data["stages"]} == {"auto", "mortgage"}


@pytest.mark.asyncio
async def test_purposes_catalog(client: AsyncClient):
    data = (await client.get("/api/v1/loans/purposes")).json()
    by_purpose = {p["purpose"]: p for p in data}
    assert by_purpose["pay_stub"]["max_age_days"] == 30
    assert by_purpose["appraisal"]["products"] == ["mortgage"]


@pytest.mark.asyncio
async def test_unknown_loan_is_404(client: AsyncClient):
    resp = await client.get(f"/api/v1/loans/{uuid.uuid4()}")
    assert resp.status_code == 404
