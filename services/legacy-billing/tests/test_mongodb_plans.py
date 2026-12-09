"""Plans-on-MongoDB parity tests. These run against the local rehearsal MongoDB
(MONGO_LOCAL_URI) holding the batch's namespaces, loaded through
migration/loader.py — never against the migration cluster.
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from app import app

pytestmark = pytest.mark.skipif(
    not os.getenv("MONGO_LOCAL_URI"), reason="MONGO_LOCAL_URI not set"
)


def test_plans_served_on_mongodb_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    response = app.test_client().get(
        "/api/v1/billing/plans", headers={"X-User-ID": "tenant"}
    )
    assert response.status_code == 200
    plans = response.get_json()
    assert [p["plan_code"] for p in plans] == ["STARTER", "GROWTH", "SCALE"]
    # Numbers are strings: the oracle backend fetches every NUMBER as Decimal
    # (fetch_decimals=True) and stringifies it; MongoDB must match byte-for-byte.
    assert plans[0] == {
        "plan_id": "10000000-0000-0000-0000-000000000001",
        "plan_code": "STARTER",
        "tier": "starter",
        "monthly_fee": "49",
        "included_units": "100",
        "overage_rate": "0.055",
    }
    assert [p["tier"] for p in plans] == ["starter", "growth", "scale"]
    assert [p["monthly_fee"] for p in plans] == ["49", "149", "499"]
    assert [p["included_units"] for p in plans] == ["100", "500", "2000"]


def test_oracle_only_endpoints_stay_gated_on_mongodb_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "mongodb")
    client = app.test_client()
    # /usage stays gated: fn_usage_rating reads rating_results (wave 4).
    response = client.get("/api/v1/billing/usage", headers={"X-User-ID": "tenant"})
    assert response.status_code == 501
    response = client.post(
        "/api/v1/billing/plan-change",
        headers={"X-User-ID": "tenant"},
        json={"plan_id": "x", "effective_on": "2026-01-01"},
    )
    assert response.status_code == 501


def test_plans_still_gated_on_postgres_backend(monkeypatch):
    monkeypatch.setenv("BILLING_BACKEND", "postgres")
    response = app.test_client().get(
        "/api/v1/billing/plans", headers={"X-User-ID": "tenant"}
    )
    assert response.status_code == 501
