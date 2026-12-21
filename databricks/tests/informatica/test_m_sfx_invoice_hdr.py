"""Parity and behavioral tests for ``m_SFX_INVOICE_HDR`` against the PowerCenter oracle."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path

from pyspark.sql import functions as F
from pyspark.sql.types import (
    DateType,
    DecimalType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import read_delta, write_delta
from databricks.pipelines.informatica.sfx_billing.m_sfx_invoice_hdr import (
    REJECT_NAME,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)

CUSTOMER_ACCOUNT_SCHEMA = StructType(
    [
        StructField("CUSTOMER_ID", LongType(), False),
        StructField("OWNER_USER_ID", LongType(), True),
        StructField("ACCOUNT_NAME", StringType(), True),
        StructField("STATUS_CD", StringType(), True),
        StructField("CURRENCY_CD", StringType(), True),
        StructField("CREATED_DT", DateType(), True),
        StructField("ACCOUNT_NUMBER", StringType(), True),
        StructField("COUNTRY_CD", StringType(), True),
        StructField("REGION_CD", StringType(), True),
    ]
)

STG_INVOICE_HDR_SCHEMA = StructType(
    [
        StructField("INVOICE_ID", LongType(), True),
        StructField("CUSTOMER_ID", LongType(), True),
        StructField("SUBSCRIPTION_ID", LongType(), True),
        StructField("INVOICE_DT", DateType(), True),
        StructField("BILL_DT", DateType(), True),
        StructField("PERIOD_START_DT", DateType(), True),
        StructField("CURRENCY_CD", StringType(), True),
        StructField("TOTAL_AMOUNT", DecimalType(14, 2), True),
        StructField("INVOICE_NUMBER", StringType(), True),
        StructField("TAX_RATE_ID", LongType(), True),
        StructField("SUBTOTAL_AMOUNT", DecimalType(14, 2), True),
        StructField("TAX_AMOUNT", DecimalType(14, 2), True),
        StructField("INVOICE_PERIOD", StringType(), True),
        StructField("PERIOD_KEY", IntegerType(), True),
        StructField("PRIOR_PERIOD_END_DT", DateType(), True),
        StructField("INVOICE_MONTH", IntegerType(), True),
        StructField("PERIOD_CLOSED_CD", StringType(), True),
        StructField("CURRENCY_CONTROL_TOTAL", DecimalType(14, 2), True),
    ]
)


def _seed_delta_from_pg(spark, config, conn, schema: str, table: str, struct: StructType) -> int:
    rows = read_pg_table(conn, schema, table)
    ordered = [tuple(r.get(f.name) for f in struct.fields) for r in rows]
    df = spark.createDataFrame(ordered, schema=struct)
    return write_delta(df, config, schema, table, mode="overwrite")


def test_m_sfx_invoice_hdr_parity_with_oracle(spark, infa_oracle, infa_config):
    # Run the legacy PowerCenter oracle for wklt_SFX_BILLING_STAGE + s_m_SFX_INVOICE_HDR.
    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings="m_SFX_STG_CUSTOMER_ACCOUNT,m_SFX_CUSTOMER_ACCOUNT,m_SFX_STG_INVOICE_HDR,m_SFX_INVOICE_HDR",
    )

    conn = infa_oracle["conn"]
    oracle_rows = read_pg_table(conn, "sfx_billing", "invoice_hdr")
    assert len(oracle_rows) > 0

    # Seed upstream Delta tables from the oracle PostgreSQL tables for standalone verification.
    _seed_delta_from_pg(spark, infa_config, conn, "sfx_billing", "customer_account", CUSTOMER_ACCOUNT_SCHEMA)
    stg_count = _seed_delta_from_pg(
        spark, infa_config, conn, "sfx_billing", "stg_invoice_hdr", STG_INVOICE_HDR_SCHEMA
    )

    metrics = run(spark, infa_config)

    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert_parity(oracle_rows, target_rows, key_cols=["INVOICE_ID"])

    assert metrics["mapping"] == "m_SFX_INVOICE_HDR"
    assert metrics["target_table"] == "sfx_billing.invoice_hdr"
    assert metrics["rows_read"] == stg_count
    assert metrics["rows_inserted"] == len(oracle_rows)
    assert metrics["rows_updated"] == 0
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == stg_count - len(oracle_rows)

    # Confirm bad-file reject count matches the PowerCenter oracle's invoice_hdr11.bad.
    bad_file = Path(infa_oracle["pmrootdir"]) / "BadFiles" / "invoice_hdr11.bad"
    oracle_rejects = len([line for line in bad_file.read_text(encoding="utf-8").splitlines() if line.strip()])
    assert metrics["rejected_rows"] == oracle_rejects

    reject_df = spark.read.format("delta").load(infa_config.reject_path(REJECT_NAME))
    assert reject_df.count() == oracle_rejects


def test_m_sfx_invoice_hdr_rerun_idempotency_upsert_and_rejects(spark, infa_oracle, infa_config):
    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings="m_SFX_STG_CUSTOMER_ACCOUNT,m_SFX_CUSTOMER_ACCOUNT,m_SFX_STG_INVOICE_HDR,m_SFX_INVOICE_HDR",
    )

    conn = infa_oracle["conn"]
    oracle_rows = read_pg_table(conn, "sfx_billing", "invoice_hdr")

    _seed_delta_from_pg(spark, infa_config, conn, "sfx_billing", "customer_account", CUSTOMER_ACCOUNT_SCHEMA)
    _seed_delta_from_pg(spark, infa_config, conn, "sfx_billing", "stg_invoice_hdr", STG_INVOICE_HDR_SCHEMA)

    # Initial load
    first_metrics = run(spark, infa_config)
    assert first_metrics["rows_inserted"] == len(oracle_rows)
    assert first_metrics["rows_updated"] == 0

    # Idempotent rerun: all valid rows exist in LKP_INVOICE_HDR -> DD_UPDATE, identical output
    rerun_metrics = run(spark, infa_config)
    assert rerun_metrics["rows_inserted"] == 0
    assert rerun_metrics["rows_updated"] == len(oracle_rows)
    assert rerun_metrics["rejected_rows"] == first_metrics["rejected_rows"]
    rerun_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert_parity(oracle_rows, rerun_rows, key_cols=["INVOICE_ID"])

    # Upsert + router rejection test:
    # 1) Update an existing invoice
    # 2) Insert a brand-new valid invoice
    # 3) Reject missing customer, NULL TOTAL_AMOUNT, and NULL INVOICE_DT
    existing = sorted(oracle_rows, key=lambda r: r["INVOICE_ID"])[0]
    valid_customer_id = existing["CUSTOMER_ID"]
    updated_invoice_id = existing["INVOICE_ID"]
    new_invoice_id = max(r["INVOICE_ID"] for r in oracle_rows) + 1000

    delta_batch = [
        # Update existing invoice
        (
            updated_invoice_id,
            valid_customer_id,
            existing["SUBSCRIPTION_ID"],
            existing["INVOICE_DT"],
            existing["BILL_DT"],
            existing["PERIOD_START_DT"],
            "USD",
            Decimal("9999.99"),
            "INV-UPDATED-001",
            existing["TAX_RATE_ID"],
            Decimal("9237.87"),
            Decimal("762.12"),
            "2026-11",
            202611,
            existing["PRIOR_PERIOD_END_DT"],
            202611,
            "Y",
            Decimal("9999.99"),
        ),
        # Insert new valid invoice
        (
            new_invoice_id,
            valid_customer_id,
            610999,
            dt.date(2026, 11, 9),
            dt.date(2026, 11, 10),
            dt.date(2026, 10, 10),
            "EUR",
            Decimal("250.00"),
            "INV-NEW-001",
            1,
            Decimal("230.95"),
            Decimal("19.05"),
            "2026-11",
            202611,
            dt.date(2026, 10, 9),
            202611,
            "N",
            Decimal("250.00"),
        ),
        # Reject: unknown customer (lkp_CUSTOMER_ID IS NULL)
        (
            new_invoice_id + 1,
            999999999,
            610999,
            dt.date(2026, 11, 9),
            dt.date(2026, 11, 10),
            dt.date(2026, 10, 10),
            "USD",
            Decimal("100.00"),
            "INV-BAD-CUST",
            1,
            Decimal("92.38"),
            Decimal("7.62"),
            "2026-11",
            202611,
            None,
            202611,
            "N",
            Decimal("100.00"),
        ),
        # Reject: NULL TOTAL_AMOUNT
        (
            new_invoice_id + 2,
            valid_customer_id,
            610999,
            dt.date(2026, 11, 9),
            dt.date(2026, 11, 10),
            dt.date(2026, 10, 10),
            "USD",
            None,
            "INV-BAD-AMT",
            1,
            Decimal("0.00"),
            Decimal("0.00"),
            "2026-11",
            202611,
            None,
            202611,
            "N",
            Decimal("0.00"),
        ),
        # Reject: NULL INVOICE_DT
        (
            new_invoice_id + 3,
            valid_customer_id,
            610999,
            None,
            dt.date(2026, 11, 10),
            dt.date(2026, 10, 10),
            "USD",
            Decimal("50.00"),
            "INV-BAD-DT",
            1,
            Decimal("46.19"),
            Decimal("3.81"),
            "2026-11",
            202611,
            None,
            202611,
            "N",
            Decimal("50.00"),
        ),
    ]
    write_delta(
        spark.createDataFrame(delta_batch, schema=STG_INVOICE_HDR_SCHEMA),
        infa_config,
        "sfx_billing",
        "stg_invoice_hdr",
        mode="overwrite",
    )

    upsert_metrics = run(spark, infa_config)
    assert upsert_metrics["rows_inserted"] == 1
    assert upsert_metrics["rows_updated"] == 1
    assert upsert_metrics["rejected_rows"] == 3

    final_df = read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE)
    assert final_df.count() == len(oracle_rows) + 1

    updated_row = final_df.filter(F.col("INVOICE_ID") == updated_invoice_id).collect()[0]
    assert updated_row["TOTAL_AMOUNT"] == Decimal("9999.99")
    assert updated_row["INVOICE_NUMBER"] == "INV-UPDATED-001"
    assert updated_row["PERIOD_CLOSED_CD"] == "Y"

    inserted_row = final_df.filter(F.col("INVOICE_ID") == new_invoice_id).collect()[0]
    assert inserted_row["TOTAL_AMOUNT"] == Decimal("250.00")
    assert inserted_row["INVOICE_NUMBER"] == "INV-NEW-001"

    reject_ids = {
        r["INVOICE_ID"]
        for r in spark.read.format("delta").load(infa_config.reject_path(REJECT_NAME)).collect()
    }
    assert reject_ids == {new_invoice_id + 1, new_invoice_id + 2, new_invoice_id + 3}
