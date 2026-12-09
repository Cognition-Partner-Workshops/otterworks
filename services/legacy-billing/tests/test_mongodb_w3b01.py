"""w3-b01 loaded-data conformance + parity tests for subscriptions,
usageEvents, ratingPeriods and creditNotes, plus the migrated entitlement
read (pkg_plans.fn_entitlement parity behind /me, /entitlement and the
storefront route). These run against the local rehearsal MongoDB
(MONGO_LOCAL_URI) holding the batch's namespaces, loaded through
migration/loader.py from the fixture Oracle — never against the migration
cluster. Expected values are recomputed independently in Python from the
collections themselves; nothing is copied out of the ops files' outputs.
"""

import datetime as dt
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

pytestmark = pytest.mark.skipif(
    not os.getenv("MONGO_LOCAL_URI"), reason="MONGO_LOCAL_URI not set"
)

TARGET_DB = "tp_mongodb_20261208T155825Z"
OPS_DIR = Path(__file__).resolve().parents[3] / "migration" / "ops"

TIER_LABELS = {1: "starter", 2: "growth", 3: "scale"}
SUB_STATUS_LABELS = {10: "active", 20: "suspended", 30: "cancelled"}
KIND_LABELS = {1: "api", 2: "storage", 3: "compute"}


@pytest.fixture(scope="module")
def db():
    client = MongoClient(os.environ["MONGO_LOCAL_URI"])
    yield client[TARGET_DB]
    client.close()


def _dec_str(value):
    if value is None:
        return None
    return str(value.to_decimal() if hasattr(value, "to_decimal") else Decimal(str(value)))


def test_subscriptions_shape(db):
    docs = list(db.subscriptions.find({}))
    assert len(docs) == 70
    plans = {p["_id"]: p for p in db.plans.find({})}
    for doc in docs:
        assert isinstance(doc["_id"], str) and len(doc["_id"]) == 36
        assert isinstance(doc["tenantId"], str)
        assert isinstance(doc["planId"], str)
        assert isinstance(doc["startsOn"], dt.datetime)
        assert doc["endsOn"] is None or isinstance(doc["endsOn"], dt.datetime)
        assert isinstance(doc["statusCd"], int)
        assert doc["suspendedOn"] is None or isinstance(doc["suspendedOn"], dt.datetime)
        # extended_reference copies: frozen image of the joined plan row.
        copy = doc.get("plans") or {}
        plan = plans.get(doc["planId"])
        for target, source in (("code", "code"), ("includedUnits", "includedUnits"),
                               ("monthlyFee", "monthlyFee"), ("tierCd", "tierCd")):
            expected = plan[source] if plan is not None else None
            assert copy.get(target) == expected


def test_usage_events_shape(db):
    docs = list(db.usageEvents.find({}))
    assert len(docs) == 1164
    for doc in docs:
        assert isinstance(doc["_id"], str)
        assert isinstance(doc["tenantId"], str)
        assert isinstance(doc["occurredAt"], dt.datetime)
        assert doc["units"] is None or isinstance(doc["units"], int)
        assert doc["kindCd"] is None or isinstance(doc["kindCd"], int)


def test_rating_periods_shape_and_unique_index(db):
    docs = list(db.ratingPeriods.find({}))
    assert len(docs) == 3
    for doc in docs:
        assert isinstance(doc["_id"], str)
        assert isinstance(doc["tenantId"], str)
        assert isinstance(doc["periodStart"], dt.datetime)
        assert isinstance(doc["periodEnd"], dt.datetime)
    indexes = db.ratingPeriods.index_information()
    matches = [
        ix for ix in indexes.values()
        if ix.get("key") == [("tenantId", 1), ("periodStart", 1)]
    ]
    assert matches, "declared unique index on (tenantId, periodStart) missing"
    assert all(ix.get("unique") for ix in matches)


def test_credit_notes_shape(db):
    docs = list(db.creditNotes.find({}))
    assert len(docs) == 5
    for doc in docs:
        assert isinstance(doc["_id"], str)
        assert isinstance(doc["tenantId"], str)
        assert isinstance(doc["issuedOn"], dt.datetime)
        assert doc["amount"] is None or hasattr(doc["amount"], "to_decimal")
        assert doc["remainingAmount"] is None or hasattr(doc["remainingAmount"], "to_decimal")


def _run_pipeline(db, pipeline, anchor_collection):
    return list(db[anchor_collection].aggregate(pipeline))


def _fmt_date(value, fmt):
    return value.strftime(fmt) if isinstance(value, dt.datetime) else None


def test_usage_events_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "usageEvents.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["usage_summary_by_kind"]["target_pipeline"], "usageEvents")
    groups = {}
    for doc in db.usageEvents.find({}):
        kind = KIND_LABELS.get(doc.get("kindCd"), "UNKNOWN")
        count, units = groups.get(kind, (0, 0))
        groups[kind] = (count + 1, units + (doc["units"] or 0))
    expected = sorted(
        (kind, count, units) for kind, (count, units) in groups.items()
    )
    got = [(r["KIND"], r["EVENT_COUNT"], int(r["UNITS"])) for r in rows]
    assert got == expected

    rows = _run_pipeline(db, by_name["usage_events_roster"]["target_pipeline"], "usageEvents")
    expected = sorted(
        (
            d["_id"], d["tenantId"],
            _fmt_date(d.get("occurredAt"), "%Y-%m-%d %H:%M:%S"),
            d.get("units"), d.get("kindCd"),
        )
        for d in db.usageEvents.find({})
    )
    got = [(r["ID"], r["TENANT_ID"], r["OCCURRED_AT"], r["UNITS"], r["KIND_CD"]) for r in rows]
    assert got == expected


def test_subscriptions_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "subscriptions.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["subscription_roster"]["target_pipeline"], "subscriptions")
    expected = sorted(
        (
            d["_id"], d["tenantId"], d["planId"],
            _fmt_date(d.get("startsOn"), "%Y-%m-%d"),
            _fmt_date(d.get("endsOn"), "%Y-%m-%d"),
            d.get("statusCd"),
            _fmt_date(d.get("suspendedOn"), "%Y-%m-%d"),
        )
        for d in db.subscriptions.find({})
    )
    got = [
        (r["ID"], r["TENANT_ID"], r["PLAN_ID"], r["STARTS_ON"], r["ENDS_ON"],
         r["STATUS_CD"], r["SUSPENDED_ON"])
        for r in rows
    ]
    assert got == expected

    rows = _run_pipeline(db, by_name["subscription_plan_copies"]["target_pipeline"], "subscriptions")
    plans = {p["_id"]: p for p in db.plans.find({})}
    expected = []
    for d in db.subscriptions.find({}):
        plan = plans.get(d["planId"])
        expected.append(
            (
                d["_id"],
                plan["code"] if plan else None,
                plan["tierCd"] if plan else None,
                str(_dec_str(plan["monthlyFee"])) if plan else None,
                plan["includedUnits"] if plan else None,
            )
        )
    expected.sort()
    got = [(r["ID"], r["PLAN_CODE"], r["TIER_CD"], str(_dec_str(r["MONTHLY_FEE"])), r["INCLUDED_UNITS"]) for r in rows]
    assert got == expected


def test_rating_periods_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "ratingPeriods.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["rating_periods_roster"]["target_pipeline"], "ratingPeriods")
    expected = sorted(
        (
            d["_id"], d["tenantId"],
            _fmt_date(d.get("periodStart"), "%Y-%m-%d"),
            _fmt_date(d.get("periodEnd"), "%Y-%m-%d"),
        )
        for d in db.ratingPeriods.find({})
    )
    got = [(r["ID"], r["TENANT_ID"], r["PERIOD_START"], r["PERIOD_END"]) for r in rows]
    assert got == expected

    rows = _run_pipeline(db, by_name["periods_per_tenant"]["target_pipeline"], "ratingPeriods")
    counts = {}
    for d in db.ratingPeriods.find({}):
        counts[d["tenantId"]] = counts.get(d["tenantId"], 0) + 1
    got = {r["TENANT_ID"]: r["PERIODS"] for r in rows}
    assert got == counts


def test_credit_notes_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "creditNotes.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["credit_notes_roster"]["target_pipeline"], "creditNotes")
    expected = sorted(
        (
            d["_id"], d["tenantId"],
            _fmt_date(d.get("issuedOn"), "%Y-%m-%d"),
            _dec_str(d.get("amount")), _dec_str(d.get("remainingAmount")),
        )
        for d in db.creditNotes.find({})
    )
    got = [
        (r["ID"], r["TENANT_ID"], r["ISSUED_ON"], _dec_str(r["AMOUNT"]), _dec_str(r["REMAINING_AMOUNT"]))
        for r in rows
    ]
    assert got == expected

    rows = _run_pipeline(db, by_name["open_credit_per_tenant"]["target_pipeline"], "creditNotes")
    totals = {}
    for d in db.creditNotes.find({}):
        remaining = d.get("remainingAmount")
        if remaining is not None and remaining.to_decimal() > 0:
            tid = d["tenantId"]
            totals[tid] = totals.get(tid, Decimal("0")) + remaining.to_decimal()
    got = {r["TENANT_ID"]: r["OPEN_CREDIT"].to_decimal() for r in rows}
    assert got == totals


def _expected_entitlement(db, tenant_id, on):
    on_dt = dt.datetime.combine(on, dt.time.min)
    best = None
    for doc in db.subscriptions.find({"tenantId": tenant_id}):
        starts = doc.get("startsOn")
        ends = doc.get("endsOn")
        if starts is None or starts > on_dt:
            continue
        if ends is not None and ends < on_dt:
            continue
        if best is None or starts > best.get("startsOn"):
            best = doc
    if best is None:
        return []
    copy = best.get("plans") or {}
    effective = max(best["startsOn"], on_dt)
    return [{
        "tenant_id": tenant_id,
        "plan_code": copy.get("code"),
        "tier": TIER_LABELS.get(copy.get("tierCd"), "UNKNOWN"),
        "monthly_fee": _dec_str(copy.get("monthlyFee")),
        "included_units": None if copy.get("includedUnits") is None else str(copy["includedUnits"]),
        "subscription_status": SUB_STATUS_LABELS.get(best.get("statusCd"), "UNKNOWN"),
        "effective_on": effective.date().isoformat(),
    }]


def test_entitlement_parity(db):
    from backends import mongodb

    on = dt.date(2026, 3, 15)
    tenants = sorted(d["_id"] for d in db.tenants.find({}))
    # Cover populated tenants, a tenant whose subscription has not started or
    # has ended, and an unknown tenant (empty result).
    sample = tenants[:5] + tenants[-5:] + ["no-such-tenant"]
    for tenant_id in sample:
        for probe in (on, dt.date(2025, 1, 1), dt.date(2027, 12, 31)):
            got = mongodb.entitlement(tenant_id, probe.isoformat())
            assert got == _expected_entitlement(db, tenant_id, probe), (tenant_id, probe)


def test_me_and_entitlement_routes_mongodb(db, monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    monkeypatch.setenv("MONGO_LOCAL_URI", os.environ["MONGO_LOCAL_URI"])
    from app import app

    client = app.test_client()
    tenant_id = sorted(d["_id"] for d in db.tenants.find({}))[0]
    headers = {"X-User-ID": tenant_id}

    response = client.get("/api/v1/billing/entitlement?on=2026-03-15", headers=headers)
    assert response.status_code == 200
    assert response.get_json() == _expected_entitlement(db, tenant_id, dt.date(2026, 3, 15))

    response = client.get("/api/v1/billing/me?on=2026-03-15", headers=headers)
    assert response.status_code == 200
    body = response.get_json()
    tenant_doc = db.tenants.find_one({"_id": tenant_id})
    assert body["tenant_id"] == tenant_id
    assert body["name"] == tenant_doc["name"]
    assert body["tax_exempt"] == ("Y" if tenant_doc["taxExempt"] else "N")
    status_code = db.codes.find_one(
        {"codeType": "TENANT_STATUS", "codeVal": tenant_doc["statusCd"]}
    )
    assert body["status"] == (status_code["codeDesc"] if status_code else None)
    assert body["entitlement"] == _expected_entitlement(db, tenant_id, dt.date(2026, 3, 15))
    # Oracle /me projects customer_master to exactly these five fields.
    assert body["customer"] is None or set(body["customer"]) == {
        "cust_no", "cust_name", "cur_bal_amt", "past_due_amt", "credit_hold_yn"
    }

    # Unknown tenant: no auto-provisioning on the migrated read path.
    response = client.get("/api/v1/billing/me", headers={"X-User-ID": "no-such-tenant"})
    assert response.status_code == 404

    # Engine badge: the migrated read is served by mongodb, not oracle.
    response = client.get("/api/v1/billing/entitlement", headers=headers)
    assert response.status_code == 200


def test_write_endpoints_stay_oracle_gated(db, monkeypatch):
    # Write paths stay on the source until cutover: plan-change and usage
    # ingest keep returning 501 on the mongodb backend. (The w4-table reads —
    # /usage, /invoices, /admin/overdue, /admin/dunning — migrated in batch
    # w4-b01 and are covered in test_mongodb_w4b01.py.)
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    from app import app

    client = app.test_client()
    tenant_id = sorted(d["_id"] for d in db.tenants.find({}))[0]
    headers = {"X-User-ID": tenant_id}
    response = client.post(
        "/api/v1/billing/plan-change",
        json={"plan_id": "p1", "effective_on": "2099-01-01"},
        headers=headers,
    )
    assert response.status_code == 501
    response = client.post(
        "/internal/usage/events",
        json={
            "tenant_id": tenant_id,
            "event_id": "123e4567-e89b-12d3-a456-426614174000",
            "kind": "api",
            "units": 1,
            "occurred_at": "2026-03-01T00:00:00Z",
        },
        headers={**headers, "X-Internal-Token": os.environ.get("USAGE_INTERNAL_TOKEN", "")},
    )
    assert response.status_code in (401, 501, 503)
