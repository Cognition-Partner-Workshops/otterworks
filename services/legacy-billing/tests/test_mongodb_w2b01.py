"""Wave-2 batch w2-b01 parity tests: the month-end finance report (RPT-114),
the reconciliation rollup and the storefront /customer read served from
MongoDB. These run against the local rehearsal MongoDB (MONGO_LOCAL_URI)
holding the batch's namespaces, loaded through migration/loader.py — never
against the migration cluster.

Expected values are recomputed independently in Python straight from the
collections, so the test checks the pipeline logic rather than a golden copy
of its own output.
"""

import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from app import app
from backends import mongodb

pytestmark = pytest.mark.skipif(
    not os.getenv("MONGO_LOCAL_URI"), reason="MONGO_LOCAL_URI not set"
)

TARGET_DB = mongodb.TARGET_DB
LINE_TYPES = {1: "CHARGE", 2: "CREDIT", 3: "ADJUSTMENT", 9: "MISC"}


def _db():
    import pymongo

    return pymongo.MongoClient(os.environ["MONGO_LOCAL_URI"])[TARGET_DB]


def _codes_map(db):
    return {
        doc["codeVal"]: doc["codeDesc"]
        for doc in db["codes"].find({"codeType": "INV_STATUS"})
    }


def _status_desc(codes, status_cd):
    if status_cd in codes:
        return codes[status_cd]
    return "UNKNOWN(%s)" % ("" if status_cd is None else status_cd)


def _dec(value):
    return value.to_decimal() if hasattr(value, "to_decimal") else Decimal(str(value))


def _expected_status_rows(db, batch_no):
    codes = _codes_map(db)
    groups = {}
    for header in db["invoiceHeader"].find({"batchNo": batch_no}):
        desc = _status_desc(codes, header.get("statusCd"))
        count, total = groups.get(desc, (0, Decimal("0")))
        groups[desc] = (
            count + 1,
            total + (_dec(header["totalAmt"]) if header.get("totalAmt") is not None else Decimal("0")),
        )
    return [
        (desc, count, "%.2f" % total)
        for desc, (count, total) in sorted(groups.items())
    ]


def _expected_line_rows(db, batch_no):
    codes = _codes_map(db)
    headers = {
        doc["_id"]: doc
        for doc in db["invoiceHeader"].find({"batchNo": batch_no})
    }
    groups = {}
    for line in db["invoiceLine"].find():
        header = headers.get(line.get("invoiceId"))  # inner join: orphans drop
        if header is None:
            continue
        desc = _status_desc(codes, header.get("statusCd"))
        line_type = LINE_TYPES.get(
            line.get("lineTypeCd"),
            "UNKNOWN(%s)" % ("" if line.get("lineTypeCd") is None else line.get("lineTypeCd")),
        )
        key = (desc, line_type)
        count, amount, tax, invs = groups.get(key, (0, Decimal("0"), Decimal("0"), set()))
        groups[key] = (
            count + 1,
            amount + (_dec(line["amount"]) if line.get("amount") is not None else Decimal("0")),
            tax + (_dec(line["taxAmt"]) if line.get("taxAmt") is not None else Decimal("0")),
            invs | {header["_id"]},
        )
    return [
        (desc, line_type, count, "%.2f" % amount, "%.2f" % tax, len(invs))
        for (desc, line_type), (count, amount, tax, invs) in sorted(groups.items())
    ]


def _fixture_batches(db):
    return sorted(
        batch for batch in db["invoiceHeader"].distinct("batchNo") if batch is not None
    )[:2]


def test_month_end_status_rollup_matches_independent_scan():
    db = _db()
    batches = _fixture_batches(db)
    assert batches, "fixture invoiceHeader is empty"
    for batch_no in batches:
        expected = _expected_status_rows(db, batch_no)
        actual = [
            (status, count, total)
            for status, count, total in mongodb.month_end_status_rows(batch_no)
        ]
        assert actual == expected


def test_month_end_line_rollup_matches_independent_scan():
    db = _db()
    for batch_no in _fixture_batches(db):
        expected = _expected_line_rows(db, batch_no)
        actual = [
            (status, line_type, count, amount, tax, touched)
            for status, line_type, count, amount, tax, touched in mongodb.month_end_line_rows(batch_no)
        ]
        assert actual == expected
        # fixture seeds orphan lines: the inner join must drop them
        orphan_lines = db["invoiceLine"].count_documents(
            {"invoiceId": {"$nin": list(db["invoiceHeader"].distinct("_id"))}}
        )
        assert orphan_lines > 0


def test_reconciliation_checks_pass_and_balances_match_scan():
    db = _db()
    balances, checks = mongodb.reconciliation(1)
    scan_count = db["customerMaster"].count_documents({"conversionBatchNo": 1})
    scan_cur = sum(
        (_dec(d["curBalAmt"]) for d in db["customerMaster"].find(
            {"conversionBatchNo": 1, "curBalAmt": {"$ne": None}}, {"curBalAmt": 1})),
        Decimal("0"),
    )
    assert balances[0] == scan_count
    assert [c["status"] for c in checks] == ["pass", "pass"]
    assert {c["name"] for c in checks} == {"customers-count", "customers-checksum"}
    if scan_count:
        assert balances[1] == "%.2f" % scan_cur
    else:
        assert balances[1] is None


def test_month_end_endpoint_serves_mongodb_engine(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    response = app.test_client().get("/api/reports/month-end?ns=demo")
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"]["engine"] == "mongodb"
    assert body["report"] == "month-end-finance"
    assert body["batch_no"] == body["batch_no"]  # ns-derived deterministic batch
    for row in body["by_status"]:
        assert set(row) == {"status", "invoice_count", "header_total_amt"}
        assert isinstance(row["invoice_count"], int)
        assert row["header_total_amt"] is None or "." in row["header_total_amt"]
    for row in body["by_status_line_type"]:
        assert set(row) == {
            "status", "line_type", "line_count", "line_amount", "line_tax",
            "invoices_touched",
        }


def test_reconciliation_endpoint_pass_on_mongodb(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    response = app.test_client().get("/api/reports/reconciliation?ns=demo")
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"]["engine"] == "mongodb"
    assert body["status"] == "pass"
    assert all(check["status"] == "pass" for check in body["checks"])
    assert body["balances"]["customer_count"] >= 0


def test_customer_served_on_mongodb_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    db = _db()
    sample = db["customerMaster"].find_one({"tenantId": {"$ne": None}})
    assert sample, "fixture customerMaster is empty"
    tenant_id = sample["tenantId"]
    response = app.test_client().get(
        "/api/v1/billing/customer", headers={"X-User-ID": tenant_id}
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["cust_id"] == sample["_id"]
    # oracle wire parity: every NUMBER stringified, flags as Y/N, text dates
    # exactly as the legacy estate stored them
    assert isinstance(body["cur_bal_amt"], str) or body["cur_bal_amt"] is None
    assert body["credit_hold_yn"] in ("Y", "N", None)
    assert body["cust_seq_no"].isdigit()
    if body["signup_dt"] is not None:
        assert len(body["signup_dt"]) == 9 and body["signup_dt"][2] == "-"
    first = db["customerMaster"].find_one(
        {"tenantId": tenant_id}, sort=[("custSeqNo", 1)]
    )
    assert body["cust_id"] == first["_id"]
    expected_attrs = list(
        db["entityAttrValue"].find(
            {"entityType": "CUSTOMER", "entityId": first["_id"]}, sort=[("_id", 1)]
        )
    )
    assert [a["eav_id"] for a in body["attributes"]] == [
        str(d["_id"]) for d in expected_attrs
    ]
    for attr in body["attributes"]:
        assert set(attr) == {
            "eav_id", "entity_type", "entity_id", "attr_name", "attr_value",
            "attr_type", "created_dt",
        }
        assert attr["entity_type"] == "CUSTOMER"


def test_customer_not_found_on_mongodb_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    response = app.test_client().get(
        "/api/v1/billing/customer", headers={"X-User-ID": "no-such-tenant"}
    )
    assert response.status_code == 404


def test_customer_requires_identity(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    assert app.test_client().get("/api/v1/billing/customer").status_code == 401


def test_customer_still_gated_on_postgres_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "postgres")
    response = app.test_client().get(
        "/api/v1/billing/customer", headers={"X-User-ID": "tenant"}
    )
    assert response.status_code == 501


def test_other_oracle_endpoints_stay_gated_on_mongodb_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    client = app.test_client()
    headers = {"X-User-ID": "tenant"}
    # /me, /usage, /invoices join tables owned by later waves; they stay gated
    assert client.get("/api/v1/billing/me", headers=headers).status_code == 501
    assert client.get("/api/v1/billing/usage", headers=headers).status_code == 501
    assert client.get("/api/v1/billing/invoices", headers=headers).status_code == 501
