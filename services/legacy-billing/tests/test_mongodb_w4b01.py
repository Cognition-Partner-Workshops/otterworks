"""w4-b01 loaded-data conformance + parity tests for ratingResults and
invoices, plus the migrated reads they unblock: /usage (fn_usage_summary +
fn_usage_rating), /invoices, /invoices/<id>/lines, /admin/overdue and
/admin/dunning. These run against the local rehearsal MongoDB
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

KIND_LABELS = {1: "api", 2: "storage", 3: "compute"}
TENANT_STATUS_LABELS = {10: "active", 20: "suspended"}


@pytest.fixture(scope="module")
def db():
    client = MongoClient(os.environ["MONGO_LOCAL_URI"])
    yield client[TARGET_DB]
    client.close()


def _dec_str(value):
    if value is None:
        return None
    return str(value.to_decimal() if hasattr(value, "to_decimal") else Decimal(str(value)))


def _fmt_date(value, fmt):
    return value.strftime(fmt) if isinstance(value, dt.datetime) else None


def _run_pipeline(db, pipeline, anchor_collection):
    return list(db[anchor_collection].aggregate(pipeline))


def test_rating_results_shape(db):
    docs = list(db.ratingResults.find({}))
    assert len(docs) == 3
    periods = {p["_id"]: p for p in db.ratingPeriods.find({})}
    for doc in docs:
        assert isinstance(doc["_id"], str)
        assert isinstance(doc["periodId"], str)
        assert isinstance(doc["subscriptionId"], str)
        assert doc["usedUnits"] is None or isinstance(doc["usedUnits"], int)
        assert doc["quotaUnits"] is None or isinstance(doc["quotaUnits"], int)
        assert doc["rolloverUnits"] is None or isinstance(doc["rolloverUnits"], int)
        assert doc["billableUnits"] is None or isinstance(doc["billableUnits"], int)
        assert doc["overageAmount"] is None or hasattr(doc["overageAmount"], "to_decimal")
        assert isinstance(doc["createdAt"], dt.datetime)
        # extended_reference copies: frozen image of the joined rating period.
        copy = doc.get("ratingPeriods") or {}
        period = periods.get(doc["periodId"])
        assert copy.get("periodStart") == (period["periodStart"] if period else None)
        assert copy.get("tenantId") == (period["tenantId"] if period else None)


def test_invoices_shape(db):
    docs = list(db.invoices.find({}))
    assert len(docs) == 4
    periods = {p["_id"]: p for p in db.ratingPeriods.find({})}
    for doc in docs:
        assert isinstance(doc["_id"], str)
        assert isinstance(doc["tenantId"], str)
        assert isinstance(doc["periodId"], str)
        assert isinstance(doc["issuedAt"], dt.datetime)
        for field in ("subtotal", "tax", "total"):
            assert doc[field] is None or hasattr(doc[field], "to_decimal")
        assert doc["statusCd"] is None or isinstance(doc["statusCd"], int)
        copy = doc.get("ratingPeriods") or {}
        period = periods.get(doc["periodId"])
        assert copy.get("periodStart") == (period["periodStart"] if period else None)
        assert copy.get("periodEnd") == (period["periodEnd"] if period else None)
        lines = doc.get("lines") or []
        assert [l["lineNo"] for l in lines] == sorted(l["lineNo"] for l in lines)
        for line in lines:
            assert isinstance(line["id"], str)
            assert isinstance(line["lineNo"], int)
            assert line["amount"] is None or hasattr(line["amount"], "to_decimal")
        attempts = doc.get("dunningAttempts") or []
        assert [a["attemptNo"] for a in attempts] == sorted(a["attemptNo"] for a in attempts)
        for attempt in attempts:
            assert isinstance(attempt["id"], str)
            assert isinstance(attempt["attemptNo"], int)
            assert isinstance(attempt["scheduledFor"], dt.datetime)


def test_invoices_indexes(db):
    indexes = db.invoices.index_information()
    expected_keys = [
        [("tenantId", 1), ("issuedAt", 1), ("_id", 1)],
        [("_id", 1), ("tenantId", 1)],
        [("dunningAttempts.scheduledFor", 1)],
        [("lines.lineNo", 1)],
        [("statusCd", 1), ("issuedAt", 1), ("_id", 1)],
        [("issuedAt", 1), ("_id", 1)],
        [("periodId", 1)],
    ]
    have = [ix.get("key") for ix in indexes.values()]
    for keys in expected_keys:
        assert keys in have, f"declared index {keys} missing"


def test_rating_results_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "ratingResults.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["rating_results_roster"]["target_pipeline"], "ratingResults")
    expected = sorted(
        (
            d["_id"], d["periodId"], d["subscriptionId"],
            d.get("usedUnits"), d.get("quotaUnits"), d.get("rolloverUnits"),
            d.get("billableUnits"), _dec_str(d.get("overageAmount")),
            _fmt_date(d.get("createdAt"), "%Y-%m-%d %H:%M:%S"),
        )
        for d in db.ratingResults.find({})
    )
    got = [
        (r["ID"], r["PERIOD_ID"], r["SUBSCRIPTION_ID"], r["USED_UNITS"],
         r["QUOTA_UNITS"], r["ROLLOVER_UNITS"], r["BILLABLE_UNITS"],
         _dec_str(r["OVERAGE_AMOUNT"]), r["CREATED_AT"])
        for r in rows
    ]
    assert got == expected

    rows = _run_pipeline(db, by_name["rollover_units_per_period"]["target_pipeline"], "ratingResults")
    groups = {}
    for d in db.ratingResults.find({}):
        count, rollover, overage = groups.get(
            d["periodId"], (0, 0, Decimal("0"))
        )
        groups[d["periodId"]] = (
            count + 1,
            rollover + (d["rolloverUnits"] or 0),
            overage + (d["overageAmount"].to_decimal() if d.get("overageAmount") is not None else Decimal("0")),
        )
    got = {
        r["PERIOD_ID"]: (r["RESULTS"], r["ROLLOVER_TOTAL"], r["OVERAGE_TOTAL"].to_decimal())
        for r in rows
    }
    assert got == groups


def test_invoices_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "invoices.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["invoices_roster"]["target_pipeline"], "invoices")
    expected = sorted(
        (
            d["_id"], d["tenantId"], d["periodId"],
            _fmt_date(d.get("issuedAt"), "%Y-%m-%d %H:%M:%S"),
            _dec_str(d.get("subtotal")), _dec_str(d.get("tax")),
            _dec_str(d.get("total")), d.get("statusCd"),
        )
        for d in db.invoices.find({})
    )
    got = [
        (r["ID"], r["TENANT_ID"], r["PERIOD_ID"], r["ISSUED_AT"],
         _dec_str(r["SUBTOTAL"]), _dec_str(r["TAX"]), _dec_str(r["TOTAL"]),
         r["STATUS_CD"])
        for r in rows
    ]
    assert got == expected

    rows = _run_pipeline(db, by_name["invoice_lines_roster"]["target_pipeline"], "invoices")
    expected = sorted(
        (
            d["_id"], line["lineNo"], line["id"], line.get("lineType"),
            line.get("description"), _dec_str(line.get("amount")),
        )
        for d in db.invoices.find({})
        for line in (d.get("lines") or [])
    )
    got = [
        (r["INVOICE_ID"], r["LINE_NO"], r["ID"], r["LINE_TYPE"],
         r["DESCRIPTION"], _dec_str(r["AMOUNT"]))
        for r in rows
    ]
    assert got == expected

    rows = _run_pipeline(db, by_name["dunning_attempts_roster"]["target_pipeline"], "invoices")
    expected = sorted(
        (
            d["_id"], a["attemptNo"], a["id"], a.get("tenantId"),
            _fmt_date(a.get("scheduledFor"), "%Y-%m-%d"), a.get("statusCd"),
        )
        for d in db.invoices.find({})
        for a in (d.get("dunningAttempts") or [])
    )
    got = [
        (r["INVOICE_ID"], r["ATTEMPT_NO"], r["ID"], r["TENANT_ID"],
         r["SCHEDULED_FOR"], r["STATUS_CD"])
        for r in rows
    ]
    assert got == expected

    rows = _run_pipeline(db, by_name["invoice_totals_by_status"]["target_pipeline"], "invoices")
    groups = {}
    for d in db.invoices.find({}):
        count, total = groups.get(d.get("statusCd"), (0, Decimal("0")))
        groups[d.get("statusCd")] = (
            count + 1,
            total + (d["total"].to_decimal() if d.get("total") is not None else Decimal("0")),
        )
    got = {
        r["STATUS_CD"]: (r["INVOICE_COUNT"], r["TOTAL_AMOUNT"].to_decimal())
        for r in rows
    }
    assert got == groups


def _add_months(d, months):
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = total // 12, total % 12 + 1
    last = __import__("calendar").monthrange(year, month)[1]
    if d.day >= __import__("calendar").monthrange(d.year, d.month)[1] or d.day > last:
        day = last
    else:
        day = d.day
    return dt.date(year, month, day)


def _oracle_round(value, scale):
    if value is None:
        return None
    return value.quantize(Decimal(1).scaleb(-scale), rounding="ROUND_HALF_UP")


def _strip(value):
    if not isinstance(value, Decimal):
        return value
    exponent = value.as_tuple().exponent
    while exponent < 0 and value == value.quantize(Decimal(1).scaleb(exponent + 1)):
        value = value.quantize(Decimal(1).scaleb(exponent + 1))
        exponent = value.as_tuple().exponent
    return value


def _num(value):
    return value.to_decimal() if hasattr(value, "to_decimal") else value


def _wire_num(value):
    return None if value is None else str(_strip(_num(value)))


def _expected_usage_summary(db, tenant_id, start, end):
    start_dt = dt.datetime.combine(start, dt.time.min)
    end_excl = dt.datetime.combine(end + dt.timedelta(days=1), dt.time.min)
    groups = {}
    for ev in db.usageEvents.find({"tenantId": tenant_id}):
        occurred = ev.get("occurredAt")
        if occurred is None or not (start_dt <= occurred < end_excl):
            continue
        kind = KIND_LABELS.get(ev.get("kindCd"), "UNKNOWN")
        count, units = groups.get(kind, (0, 0))
        groups[kind] = (count + 1, units + (ev["units"] or 0))
    return [
        {"kind": kind, "event_count": str(count), "units": str(units)}
        for kind, (count, units) in sorted(groups.items())
    ]


def _expected_usage_rating(db, tenant_id, start, end):
    start_dt = dt.datetime.combine(start, dt.time.min)
    end_dt = dt.datetime.combine(end, dt.time.min)
    best = None
    for doc in db.subscriptions.find({"tenantId": tenant_id}):
        starts = doc.get("startsOn")
        ends = doc.get("endsOn")
        if starts is None or starts > end_dt:
            continue
        if ends is not None and ends < start_dt:
            continue
        if best is None or starts > best.get("startsOn"):
            best = doc
    plan = db.plans.find_one({"_id": best["planId"]}) if best and best.get("planId") else None
    included = _num(plan["includedUnits"]) if plan else None
    rate = _num(plan["overageRate"]) if plan else None

    end_excl = dt.datetime.combine(end + dt.timedelta(days=1), dt.time.min)
    used = 0
    for ev in db.usageEvents.find({"tenantId": tenant_id}):
        occurred = ev.get("occurredAt")
        if occurred is not None and start_dt <= occurred < end_excl and ev.get("units") is not None:
            used += ev["units"]

    cutoff = dt.datetime.combine(_add_months(start, -3), dt.time.min)
    period_ids = {
        p["_id"]
        for p in db.ratingPeriods.find({"tenantId": tenant_id})
        if p.get("periodStart") is not None and cutoff <= p["periodStart"] < start_dt
    }
    prior = 0
    for rr in db.ratingResults.find({}):
        if rr.get("periodId") in period_ids and rr.get("rolloverUnits") is not None:
            prior += rr["rolloverUnits"]

    if included is not None:
        prior = min(2 * included, prior)
    rollover = min(prior, included * 2) if included is not None else prior
    diff = None if included is None else used - rollover - included
    billable = max(diff if diff is not None else 0, 0)
    first = min(billable, 101)
    second = max(billable - 101, 0)
    overage = None if rate is None else _oracle_round(
        Decimal(first) * rate + Decimal(second) * rate * Decimal("1.5"), 2
    )

    if (
        best is not None
        and best.get("statusCd") == 20
        and best.get("suspendedOn") is not None
        and start_dt <= best["suspendedOn"] <= end_dt
    ):
        suspended = best["suspendedOn"].date()
        factor = Decimal((end - suspended).days + 1) / Decimal((end - start).days + 1)
        billable = int(_oracle_round(Decimal(billable) * factor, 0))
        overage = _oracle_round(overage * factor, 2) if overage is not None else None

    return [{
        "tenant_id": tenant_id,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "used_units": str(used),
        "quota_units": _wire_num(included),
        "rollover_units": str(rollover) if rollover is not None else None,
        "billable_units": str(billable),
        "first_tier_units": str(first),
        "second_tier_units": str(second),
        "overage_amount": _wire_num(overage),
    }]


def test_usage_parity(db):
    from backends import mongodb

    tenants = sorted(d["_id"] for d in db.tenants.find({}))
    sample = tenants[:3] + tenants[-3:] + ["no-such-tenant"]
    periods = sorted(db.ratingPeriods.find({}), key=lambda p: p["_id"])
    probes = [
        (p["periodStart"].date(), p["periodEnd"].date()) for p in periods
    ] + [(dt.date(2025, 1, 1), dt.date(2025, 1, 31)), (dt.date(2027, 12, 1), dt.date(2027, 12, 31))]
    for tenant_id in sample:
        for start, end in probes:
            got_summary = mongodb.usage_summary(tenant_id, start.isoformat(), end.isoformat())
            assert got_summary == _expected_usage_summary(db, tenant_id, start, end), (tenant_id, start)
            got_rating = mongodb.usage_rating(tenant_id, start.isoformat(), end.isoformat())
            assert got_rating == _expected_usage_rating(db, tenant_id, start, end), (tenant_id, start)


def test_invoices_read_parity(db):
    from backends import mongodb

    periods = {p["_id"]: p for p in db.ratingPeriods.find({})}
    tenants = sorted(d["_id"] for d in db.invoices.find({}, projection={"tenantId": 1}))
    for tenant_id in set(tenants):
        got = mongodb.list_invoices(tenant_id)
        expected = []
        for doc in db.invoices.find({"tenantId": tenant_id}):
            period = periods.get(doc.get("periodId"))
            if period is None:
                continue
            code = db.codes.find_one({"codeType": "INV_STATUS", "codeVal": doc.get("statusCd")})
            expected.append(
                {
                    "invoice_id": doc["_id"],
                    "period_start": period["periodStart"].date().isoformat(),
                    "period_end": period["periodEnd"].date().isoformat(),
                    "subtotal": _wire_num(doc.get("subtotal")),
                    "tax": _wire_num(doc.get("tax")),
                    "total": _wire_num(doc.get("total")),
                    "status": code["codeDesc"] if code else None,
                }
            )
        expected.sort(
            key=lambda row: (
                next(d["issuedAt"] for d in db.invoices.find({"_id": row["invoice_id"]})),
                row["invoice_id"],
            ),
            reverse=True,
        )
        assert got == expected, tenant_id

    for doc in db.invoices.find({}):
        got = mongodb.invoice_lines(doc["_id"])
        expected = [
            {
                "line_no": _wire_num(line.get("lineNo")),
                "line_type": line.get("lineType"),
                "description": line.get("description"),
                "amount": _wire_num(line.get("amount")),
            }
            for line in sorted(doc.get("lines") or [], key=lambda l: l.get("lineNo") or 0)
        ]
        assert got == expected, doc["_id"]
        assert mongodb.invoice_owned(doc["_id"], doc["tenantId"])
        assert not mongodb.invoice_owned(doc["_id"], "no-such-tenant")


def test_overdue_and_dunning_parity(db):
    from backends import mongodb

    as_of = dt.date(2026, 12, 9)
    cutoff = dt.datetime.combine(as_of, dt.time.min)
    tenants = {t["_id"]: t.get("statusCd") for t in db.tenants.find({})}
    expected = []
    for doc in db.invoices.find({"statusCd": 40}):
        issued = doc.get("issuedAt")
        if issued is None or issued >= cutoff:
            continue
        expected.append(
            {
                "tenant_id": doc.get("tenantId"),
                "invoice_id": doc["_id"],
                "total": _wire_num(doc.get("total")),
                "days_overdue": str((as_of - issued.date()).days),
                "tenant_status": TENANT_STATUS_LABELS.get(
                    tenants.get(doc.get("tenantId")), "UNKNOWN"
                ),
            }
        )
    expected.sort(key=lambda row: (next(d["issuedAt"] for d in db.invoices.find({"_id": row["invoice_id"]})), row["invoice_id"]))
    assert mongodb.overdue(as_of.isoformat()) == expected

    codes = {
        c["codeVal"]: c.get("codeDesc")
        for c in db.codes.find({"codeType": "DUN_STATUS"})
    }
    expected_dunning = []
    for doc in db.invoices.find({}):
        for a in doc.get("dunningAttempts") or []:
            if a.get("scheduledFor") is None or a["scheduledFor"] > cutoff:
                continue
            expected_dunning.append(
                {
                    "id": a.get("id"),
                    "tenant_id": a.get("tenantId"),
                    "invoice_id": doc["_id"],
                    "attempt_no": _wire_num(a.get("attemptNo")),
                    "scheduled_for": a["scheduledFor"].date().isoformat(),
                    "status": codes.get(a.get("statusCd")),
                }
            )
    expected_dunning.sort(
        key=lambda row: (row["scheduled_for"], row["id"] or ""), reverse=True
    )
    got = mongodb.dunning_attempts(as_of.isoformat())
    assert got == expected_dunning[:200]


def test_usage_invoice_routes_mongodb(db, monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    monkeypatch.setenv("MONGO_LOCAL_URI", os.environ["MONGO_LOCAL_URI"])
    from app import app

    client = app.test_client()
    invoice = db.invoices.find_one({})
    tenant_id = invoice["tenantId"]
    headers = {"X-User-ID": tenant_id}

    period = db.ratingPeriods.find_one({"_id": invoice["periodId"]})
    start = period["periodStart"].date().isoformat()
    end = period["periodEnd"].date().isoformat()

    response = client.get(
        f"/api/v1/billing/usage?period_start={start}&period_end={end}",
        headers=headers,
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["summary"] == _expected_usage_summary(
        db, tenant_id, dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    )
    assert body["rating"] == _expected_usage_rating(
        db, tenant_id, dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    )
    assert len(body["events"]) <= 50

    response = client.get("/api/v1/billing/invoices", headers=headers)
    assert response.status_code == 200
    expected_ids = sorted(
        (d["_id"] for d in db.invoices.find({"tenantId": tenant_id})),
        reverse=True,
    )
    got_ids = [row["invoice_id"] for row in response.get_json()]
    assert sorted(got_ids, reverse=True) == expected_ids
    for row in response.get_json():
        doc = db.invoices.find_one({"_id": row["invoice_id"]})
        assert row["total"] == _wire_num(doc.get("total"))
        assert row["subtotal"] == _wire_num(doc.get("subtotal"))

    response = client.get(
        f"/api/v1/billing/invoices/{invoice['_id']}/lines", headers=headers
    )
    assert response.status_code == 200
    lines = sorted(invoice.get("lines") or [], key=lambda l: l.get("lineNo") or 0)
    assert response.get_json() == [
        {
            "line_no": _wire_num(line.get("lineNo")),
            "line_type": line.get("lineType"),
            "description": line.get("description"),
            "amount": _wire_num(line.get("amount")),
        }
        for line in lines
    ]

    # An invoice owned by a different tenant is a 404.
    other = db.invoices.find_one({"tenantId": {"$ne": tenant_id}})
    if other is not None:
        response = client.get(
            f"/api/v1/billing/invoices/{other['_id']}/lines", headers=headers
        )
        assert response.status_code == 404

    response = client.get(
        "/api/v1/billing/admin/overdue?as_of=2026-12-09",
        headers={**headers, "X-User-Roles": "ADMIN"},
    )
    assert response.status_code == 200
    for row in response.get_json():
        assert row.get("amount") == row.get("total")

    response = client.get(
        "/api/v1/billing/admin/dunning?as_of=2026-12-09",
        headers={**headers, "X-User-Roles": "ADMIN"},
    )
    assert response.status_code == 200

    # Unknown tenant: no auto-provisioning on the migrated read path.
    response = client.get("/api/v1/billing/invoices", headers={"X-User-ID": "no-such-tenant"})
    assert response.status_code == 200
    assert response.get_json() == []
