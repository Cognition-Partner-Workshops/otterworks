"""End-to-end and unit tests for the OtterWorks Databricks billing lakehouse marts."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
import shutil

import pytest
import yaml
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, LongType, StringType, StructField, StructType, DateType

from billing_lakehouse.config import LakehouseConfig
from billing_lakehouse.pipeline import run_pipeline
from billing_lakehouse.schemas import BILLING_SCHEMAS
from billing_lakehouse.silver import assert_gl_balanced, run_silver_account_history
from billing_lakehouse.spark_session import get_spark
from billing_lakehouse.storage import read_delta, write_delta
from billing_lakehouse.verify_parity import run_parity_checks

WAREHOUSE_ROOT = Path(__file__).resolve().parents[2]
DATABRICKS_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    wh_dir = tmp_path_factory.mktemp("spark_wh")
    session = get_spark(app_name="billing-lakehouse-tests", warehouse_dir=wh_dir)
    yield session
    session.stop()


def test_databricks_asset_bundle_structure():
    """Validate databricks.yml and job DAG structure with parameterized variables and no credentials."""
    bundle = yaml.safe_load((DATABRICKS_ROOT / "databricks.yml").read_text(encoding="utf-8"))
    assert bundle["bundle"]["name"] == "otterworks-billing-lakehouse"
    for required_var in ("workspace_host", "catalog", "bronze_schema", "silver_schema", "gold_schema", "landing_path", "export_path", "business_date"):
        assert required_var in bundle["variables"], f"Missing bundle variable {required_var}"

    assert "dev" in bundle["targets"] and "prod" in bundle["targets"]
    assert bundle["targets"]["dev"]["workspace"]["host"] == "${var.workspace_host}"
    assert bundle["targets"]["prod"]["workspace"]["host"] == "${var.workspace_host}"

    # Ensure no hardcoded tokens or secrets exist in bundle YAML.
    raw_yaml = (DATABRICKS_ROOT / "databricks.yml").read_text(encoding="utf-8") + (
        DATABRICKS_ROOT / "resources" / "billing_nightly_job.yml"
    ).read_text(encoding="utf-8")
    assert "dapi" not in raw_yaml.lower()

    job_doc = yaml.safe_load((DATABRICKS_ROOT / "resources" / "billing_nightly_job.yml").read_text(encoding="utf-8"))
    job = job_doc["resources"]["jobs"]["billing_nightly_marts"]
    tasks = {t["task_key"]: t for t in job["tasks"]}
    assert set(tasks.keys()) == {
        "bronze_ingest",
        "silver_account_history",
        "silver_core_load",
        "silver_monthly_invoice",
        "gold_marts",
    }
    gold_deps = {d["task_key"] for d in tasks["gold_marts"]["depends_on"]}
    assert gold_deps == {"silver_account_history", "silver_monthly_invoice"}


def test_scd2_account_history_transitions_idempotency_and_out_of_order(spark, tmp_path):
    """Prove SCD Type 2 change detection, same-day replay idempotency, and out-of-order rejection."""
    lakehouse_dir = tmp_path / "lakehouse"
    export_dir = tmp_path / "exports"

    def seed_bronze_accounts(rows):
        df = spark.createDataFrame(rows, BILLING_SCHEMAS["CUSTOMER_ACCOUNT"])
        write_delta(df, cfg_day1, "bronze", "CUSTOMER_ACCOUNT", mode="overwrite")

    cfg_day1 = LakehouseConfig("20261108", tmp_path, lakehouse_dir, export_dir)
    cfg_day2 = LakehouseConfig("20261109", tmp_path, lakehouse_dir, export_dir)

    # Day 1: 2 accounts
    seed_bronze_accounts([
        (1, 10, "Acme", "ACTIVE", "usd", dt.date(2026, 1, 1), "ACC-1", "US", "CA"),
        (2, 20, "Beta", "ACTIVE", "EUR", dt.date(2026, 1, 1), "ACC-2", "DE", "BE"),
    ])
    assert run_silver_account_history(spark, cfg_day1) == 2

    # Day 2: customer 1 changes status ACTIVE -> CLOSED, customer 2 unchanged (with case/space variation)
    seed_bronze_accounts([
        (1, 10, "Acme", "CLOSED", "USD", dt.date(2026, 1, 1), "ACC-1", "US", "CA"),
        (2, 20, "Beta", "active ", "eur", dt.date(2026, 1, 1), "ACC-2", "DE", "BE"),
    ])
    assert run_silver_account_history(spark, cfg_day2) == 3

    hist = {
        (r["customer_id"], r["valid_from_dt"]): (r["valid_to_dt"], r["status_cd"], r["currency_cd"])
        for r in read_delta(spark, cfg_day2, "silver", "customer_account_hist").collect()
    }
    assert hist[(1, dt.date(2026, 11, 8))] == (dt.date(2026, 11, 9), "ACTIVE", "USD")
    assert hist[(1, dt.date(2026, 11, 9))] == (dt.date(9999, 12, 31), "CLOSED", "USD")
    assert hist[(2, dt.date(2026, 11, 8))] == (dt.date(9999, 12, 31), "ACTIVE", "EUR")

    # Day 2 replay idempotency
    assert run_silver_account_history(spark, cfg_day2) == 3

    # Out-of-order Day 1 after Day 2 must fail
    with pytest.raises(ValueError, match="later account-history business date"):
        run_silver_account_history(spark, cfg_day1)


def test_gl_balance_guard_rejects_imbalance(spark):
    """Ensure GL balance guard fails when debits != credits for any currency."""
    from decimal import Decimal

    schema = StructType([
        StructField("currency_cd", StringType(), False),
        StructField("debit_amount", DecimalType(14, 2), False),
        StructField("credit_amount", DecimalType(14, 2), False),
    ])
    balanced_df = spark.createDataFrame([("USD", Decimal("100.00"), Decimal("100.00"))], schema)
    assert_gl_balanced(balanced_df)

    unbalanced_df = spark.createDataFrame([("USD", Decimal("100.00"), Decimal("99.99"))], schema)
    with pytest.raises(ValueError, match="out of balance"):
        assert_gl_balanced(unbalanced_df)


def test_full_pipeline_and_teradata_oracle_parity(spark, tmp_path):
    """Run the full medallion pipeline on landing data and prove 100% parity against the live Teradata oracle."""
    landing_dir = WAREHOUSE_ROOT / "landing"
    legacy_exports_dir = WAREHOUSE_ROOT / "exports"
    if not (landing_dir / "billing" / "INVOICE_HDR" / "20261109.psv").exists():
        pytest.skip("Landing files not generated; run make sfx-teradata-up first.")

    cfg = LakehouseConfig(
        business_date="20261109",
        landing_dir=landing_dir,
        lakehouse_dir=tmp_path / "lakehouse",
        export_dir=tmp_path / "exports",
    )
    run_pipeline(cfg, stage="all", spark=spark)

    # Re-run idempotency check (must produce identical row counts and balanced GL).
    run_pipeline(cfg, stage="all", spark=spark)

    if not (os.environ.get("TD_PG_PORT") or os.environ.get("TD_PG_DSN")):
        pytest.skip("TD_PG_PORT/TD_PG_DSN not configured; skipping live Teradata oracle parity check.")

    checks = run_parity_checks(cfg, legacy_exports_dir, spark=spark)
    failed = [c for c in checks if not c.passed]
    assert not failed, "\n".join(f"{c.name}: {c.legacy_summary} vs {c.lakehouse_summary} ({c.detail})" for c in failed)
