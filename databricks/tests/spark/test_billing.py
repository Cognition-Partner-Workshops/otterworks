"""Parity tests for the billing Spark-to-Databricks PySpark + Delta Lake pipelines."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path
from unittest import mock

import pytest

from databricks.common.parity import assert_parity, df_to_dicts
from databricks.common.runtime import (
    PipelineConfig,
    read_delta,
    read_spark_landing,
    write_delta,
)
from databricks.pipelines.spark.billing import (
    billing_churn_score,
    billing_gl_trial_balance,
    billing_invoice_summary_daily,
    billing_payment_aging,
    billing_revenue_by_plan,
    billing_usage_append_daily,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
LEGACY_PY_DIR = REPO_ROOT / "etl" / "spark" / "jobs" / "py"


def _run_legacy_py_job(spark, spark_fixture_dir: Path, lake_dir: Path, job_name: str, monkeypatch) -> Path:
    """Execute the legacy Spark Python job script against spark_fixture_dir into a temp Parquet lake."""
    if str(LEGACY_PY_DIR) not in sys.path:
        sys.path.insert(0, str(LEGACY_PY_DIR))

    monkeypatch.setenv("LANDING_DIR", str(spark_fixture_dir))
    monkeypatch.setenv("LAKE_DIR", str(lake_dir))

    import common.runtime as legacy_runtime

    def _parquet_only_save(frame, area, name, jdbc_table=None, mode="overwrite"):
        frame.write.mode(mode).parquet(str(lake_dir / area / name))

    def _landing_backed_jdbc_read(spark_session, table):
        table_name = table.split(".")[-1].upper()
        return legacy_runtime.landing(spark_session, table_name)

    with (
        mock.patch.object(legacy_runtime, "session", return_value=spark),
        mock.patch.object(legacy_runtime, "save", side_effect=_parquet_only_save),
        mock.patch.object(legacy_runtime, "jdbc_read", side_effect=_landing_backed_jdbc_read),
        mock.patch.object(spark, "stop", lambda: None),
    ):
        runpy.run_path(str(LEGACY_PY_DIR / f"{job_name}.py"), run_name="__main__")

    return lake_dir / "billing" / job_name


@pytest.mark.parametrize(
    ("module", "job_name", "key_cols", "float_tol"),
    [
        (billing_invoice_summary_daily, "billing_invoice_summary_daily", ["CUSTOMER_ID", "INVOICE_DATE"], 1e-6),
        (billing_revenue_by_plan, "billing_revenue_by_plan", ["PLAN_ID", "PLAN_NAME"], 1e-6),
        (billing_payment_aging, "billing_payment_aging", ["INVOICE_ID", "PAID_AMOUNT", "DAYS_LATE"], 1e-6),
        (billing_usage_append_daily, "billing_usage_append_daily", ["USAGE_ID"], 1e-6),
        (
            billing_gl_trial_balance,
            "billing_gl_trial_balance",
            ["GL_ACCOUNT_ID", "PERIOD", "CURRENCY_CODE"],
            1e-6,
        ),
        (billing_churn_score, "billing_churn_score", ["SUBSCRIPTION_ID"], 1e-6),
    ],
)
def test_billing_job_parity(
    spark,
    spark_fixture_dir,
    tmp_path,
    monkeypatch,
    module,
    job_name,
    key_cols,
    float_tol,
):
    legacy_lake = tmp_path / "legacy_lake"
    oracle_path = _run_legacy_py_job(spark, spark_fixture_dir, legacy_lake, job_name, monkeypatch)
    oracle_rows = df_to_dicts(spark.read.parquet(str(oracle_path)))
    assert len(oracle_rows) > 0

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
    )
    meta = module.run(spark, cfg)

    assert meta == {
        "job": job_name,
        "domain": "billing",
        "target_schema": "sfx_spark_billing",
        "target_table": job_name,
        "rows_written": len(oracle_rows),
    }

    target_df = read_delta(spark, cfg, "sfx_spark_billing", job_name)
    target_rows = df_to_dicts(target_df)
    assert_parity(oracle_rows, target_rows, key_cols=key_cols, float_tol=float_tol)


def test_billing_payment_aging_reads_upstream_delta(spark, spark_fixture_dir, tmp_path, monkeypatch):
    legacy_lake = tmp_path / "legacy_lake"
    oracle_path = _run_legacy_py_job(spark, spark_fixture_dir, legacy_lake, "billing_payment_aging", monkeypatch)
    oracle_rows = df_to_dicts(spark.read.parquet(str(oracle_path)))

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(tmp_path / "empty_landing"),
    )
    landing_cfg = PipelineConfig(delta_root=cfg.delta_root, landing_dir=str(spark_fixture_dir))
    write_delta(read_spark_landing(spark, landing_cfg, "PAYMENT"), cfg, "sfx_billing", "payment")
    write_delta(read_spark_landing(spark, landing_cfg, "INVOICE_HDR"), cfg, "sfx_billing", "invoice_hdr")

    meta = billing_payment_aging.run(spark, cfg)
    assert meta["rows_written"] == len(oracle_rows)

    target_rows = df_to_dicts(read_delta(spark, cfg, "sfx_spark_billing", "billing_payment_aging"))
    assert_parity(oracle_rows, target_rows, key_cols=["INVOICE_ID", "PAID_AMOUNT", "DAYS_LATE"])


def test_billing_usage_append_daily_preserves_append_mode(spark, spark_fixture_dir, tmp_path, monkeypatch):
    legacy_lake = tmp_path / "legacy_lake"
    _run_legacy_py_job(spark, spark_fixture_dir, legacy_lake, "billing_usage_append_daily", monkeypatch)
    oracle_path = _run_legacy_py_job(spark, spark_fixture_dir, legacy_lake, "billing_usage_append_daily", monkeypatch)
    oracle_rows = df_to_dicts(spark.read.parquet(str(oracle_path)))

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
    )
    meta1 = billing_usage_append_daily.run(spark, cfg)
    meta2 = billing_usage_append_daily.run(spark, cfg)

    assert meta1["rows_written"] > 0
    assert meta2["rows_written"] == meta1["rows_written"]

    target_rows = df_to_dicts(read_delta(spark, cfg, "sfx_spark_billing", "billing_usage_append_daily"))
    assert len(target_rows) == 2 * meta1["rows_written"]
    assert_parity(oracle_rows, target_rows, key_cols=["USAGE_ID"])
