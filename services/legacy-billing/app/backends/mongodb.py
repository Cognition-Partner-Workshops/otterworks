"""MongoDB backend for the migrated slices of the billing estate.

Wave 1 migrates the plans reference data only: list_plans runs the same
filter/tier-mapping/ordering as pkg_plans.fn_list_plans
(db/oracle/packages/02_pkg_plans.sql) against the plans collection. Everything
else stays on Oracle until its own batch lands, so this module implements only
what has migrated.

Connection: MONGO_LOCAL_URI env var (the run's target URI secret name; tests
and tours point it at the local rehearsal MongoDB, harness runs at the
migration cluster). The database is the run's committed target database.
"""

import os

import pymongo

NAME = "mongodb"

TARGET_DB = "tp_mongodb_20261208T155825Z"

_TIER_DECODE = {
    "$switch": {
        "branches": [
            {"case": {"$eq": ["$tierCd", 1]}, "then": "starter"},
            {"case": {"$eq": ["$tierCd", 2]}, "then": "growth"},
            {"case": {"$eq": ["$tierCd", 3]}, "then": "scale"},
        ],
        "default": "UNKNOWN",
    }
}

# NVL(active_yn,'N')='Y' -> active is true; ORDER BY monthly_fee, code. Keys are
# lowercased to match the row dicts the oracle backend's rows() produces.
LIST_PLANS_PIPELINE = [
    {"$match": {"active": True}},
    {
        "$project": {
            "_id": 0,
            "plan_id": "$_id",
            "code": 1,
            "tier": _TIER_DECODE,
            "monthly_fee": "$monthlyFee",
            "included_units": "$includedUnits",
            "overage_rate": "$overageRate",
        }
    },
    {"$sort": {"monthly_fee": 1, "code": 1}},
]


def _json_value(value):
    # Parity with the oracle backend: oracle_conn sets fetch_decimals=True, so
    # every NUMBER arrives as Decimal and oracle._json_value stringifies it —
    # included_units too. Mirror that exactly or the /plans payload changes.
    if hasattr(value, "to_decimal"):  # BSON Decimal128
        return str(value.to_decimal())
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


def _collection(name):
    client = pymongo.MongoClient(os.environ["MONGO_LOCAL_URI"])
    return client[TARGET_DB][name]


def health():
    _collection("plans").database.client.admin.command("ping")


def list_plans():
    return [
        {key: _json_value(value) for key, value in row.items()}
        for row in _collection("plans").aggregate(LIST_PLANS_PIPELINE)
    ]
