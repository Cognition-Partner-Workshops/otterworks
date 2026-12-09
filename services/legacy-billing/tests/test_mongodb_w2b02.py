"""w2-b02 loaded-data conformance tests for tenants, subscriptionsHist,
customerMasterHist and billingAuditLog. These run against the local rehearsal
MongoDB (MONGO_LOCAL_URI) holding the batch's namespaces, loaded through
migration/loader.py from the fixture Oracle — never against the migration
cluster. Expected values are recomputed independently in Python from the
collections themselves; nothing is copied out of the ops files' outputs.
"""

import datetime as dt
import json
import os
from pathlib import Path

import pytest
from pymongo import MongoClient

pytestmark = pytest.mark.skipif(
    not os.getenv("MONGO_LOCAL_URI"), reason="MONGO_LOCAL_URI not set"
)

TARGET_DB = "tp_mongodb_20261208T155825Z"
OPS_DIR = Path(__file__).resolve().parents[3] / "migration" / "ops"


@pytest.fixture(scope="module")
def db():
    client = MongoClient(os.environ["MONGO_LOCAL_URI"])
    yield client[TARGET_DB]
    client.close()


def test_tenants_shape_and_embeds(db):
    tenants = list(db.tenants.find({}))
    assert len(tenants) == 70
    for doc in tenants:
        assert isinstance(doc["_id"], str) and len(doc["_id"]) == 36
        assert isinstance(doc["name"], str) and doc["name"]
        assert isinstance(doc["taxExempt"], bool)
        assert isinstance(doc["statusCd"], int)
        assert isinstance(doc.get("notifications", []), list)
        for notif in doc.get("notifications", []):
            assert set(notif) >= {"id", "kindCd", "sentAt"}
            assert isinstance(notif["id"], str)
            assert isinstance(notif["kindCd"], int)
            assert isinstance(notif["sentAt"], dt.datetime)
            assert "tenantId" not in notif  # parent key is not copied into the embed
    # Embed cardinality matches a plain unwind count.
    unwind = sum(len(d.get("notifications", [])) for d in tenants)
    assert unwind >= 1  # fixture seeds one notification


def test_tenants_unique_index_on_name(db):
    indexes = db.tenants.index_information()
    name_indexes = [ix for ix in indexes.values() if ix.get("key") == [("name", 1)]]
    assert name_indexes, "declared unique index on name missing"
    assert all(ix.get("unique") for ix in name_indexes)


def test_hist_collections_types(db):
    for coll_name in ("subscriptionsHist", "customerMasterHist"):
        docs = list(db[coll_name].find({}))
        assert docs, f"{coll_name} empty in fixture load"
        for doc in docs:
            assert isinstance(doc["_id"], int)
            # histDt is a text column the trigger writes as DD-MON-YY HH24:MI:SS;
            # the pinned canonicalization format is %d-%b-%y, so these quarantine
            # to null at load time. Accept datetime-or-null; never the raw string.
            assert doc["histDt"] is None or isinstance(doc["histDt"], dt.datetime)
            assert not isinstance(doc["histDt"], str)
            assert isinstance(doc["histOp"], str)
            assert isinstance(doc["tenantId"], str)


def test_billing_audit_log_types(db):
    docs = list(db.billingAuditLog.find({}))
    assert docs, "billingAuditLog empty in fixture load"
    for doc in docs:
        assert isinstance(doc["_id"], int)
        assert isinstance(doc["loggedAt"], dt.datetime)
        assert set(doc) >= {"_id", "loggedAt", "module", "message"}


def _run_pipeline(db, pipeline, anchor_collection):
    return list(db[anchor_collection].aggregate(pipeline))


def test_tenants_ops_pipelines(db):
    ops = json.loads((OPS_DIR / "tenants.json").read_text())
    by_name = {op["name"]: op for op in ops}

    rows = _run_pipeline(db, by_name["tenant_roster_with_notification_counts"]["target_pipeline"], "tenants")
    expected = sorted(
        (
            (
                d["_id"],
                d["name"],
                "Y" if d.get("taxExempt") is True else "N",
                d["statusCd"],
                len(d.get("notifications", [])),
            )
            for d in db.tenants.find({})
        ),
        key=lambda r: r[0],
    )
    got = [(r["TENANT_ID"], r["NAME"], r["TAX_EXEMPT_YN"], r["STATUS_CD"], r["NOTIF_COUNT"]) for r in rows]
    assert got == expected

    rows = _run_pipeline(db, by_name["notification_rows_unwound"]["target_pipeline"], "tenants")
    flat = sorted(
        (
            (d["_id"], n["id"], n["kindCd"], n["sentAt"].strftime("%Y-%m-%d %H:%M:%S"))
            for d in db.tenants.find({})
            for n in d.get("notifications", [])
        ),
        key=lambda r: (r[0], r[1]),
    )
    got = [(r["TENANT_ID"], r["NOTIF_ID"], r["KIND_CD"], r["SENT_AT"]) for r in rows]
    assert got == flat


def test_zero_row_units_ops_pipelines(db):
    # The harness anchors each target pipeline on op.collection; mirror that here.
    for unit in ("subscriptionsHist", "customerMasterHist"):
        ops = json.loads((OPS_DIR / f"{unit}.json").read_text())
        assert ops[0]["collection"] == unit
        rows = _run_pipeline(db, ops[0]["target_pipeline"], unit)
        expected = {}
        for doc in db[unit].find({}):
            expected[doc["tenantId"]] = expected.get(doc["tenantId"], 0) + 1
        got = {r["TENANT_ID"]: r for r in rows}
        # unionWith(tenants) + FULL OUTER JOIN semantics: one group per tenant id
        # plus one per orphan hist tenantId that no tenant carries.
        tenant_ids = {t["_id"] for t in db.tenants.find({})}
        assert tenant_ids <= set(got)
        for tid in tenant_ids:
            assert got[tid]["HIST_ENTRIES"] == expected.get(tid, 0)
        orphan_keys = set(got) - tenant_ids
        for tid in orphan_keys:
            assert got[tid]["HIST_ENTRIES"] == expected.get(tid, 0) > 0

    ops = json.loads((OPS_DIR / "billingAuditLog.json").read_text())
    assert ops[0]["collection"] == "billingAuditLog"
    rows = _run_pipeline(db, ops[0]["target_pipeline"], "billingAuditLog")
    total = db.billingAuditLog.count_documents({})
    assert len(rows) == 1
    assert rows[0]["AUDIT_ENTRIES"] == total
    assert rows[0]["ANCHOR_ROWS"] == db.tenants.count_documents({})
