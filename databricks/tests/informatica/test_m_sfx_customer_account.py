"""Parity and behavioral tests for Informatica mapping m_SFX_CUSTOMER_ACCOUNT."""

from __future__ import annotations

import datetime as dt

from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import read_delta, write_delta
from databricks.pipelines.informatica.sfx_billing.m_sfx_customer_account import (
    REJECT_NAME,
    SESSION_DISABLED,
    run,
)

STG_SCHEMA = StructType([
    StructField("CUSTOMER_ID", LongType(), True),
    StructField("OWNER_USER_ID", LongType(), True),
    StructField("ACCOUNT_NAME", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CURRENCY_CD", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
    StructField("ACCOUNT_NUMBER", StringType(), True),
    StructField("COUNTRY_CD", StringType(), True),
    StructField("REGION_CD", StringType(), True),
])


def _seed_stg_customer_account(spark, config, rows: list[dict]) -> None:
    tuples = [
        (
            r["CUSTOMER_ID"],
            r["OWNER_USER_ID"],
            r["ACCOUNT_NAME"],
            r["STATUS_CD"],
            r["CURRENCY_CD"],
            r["CREATED_DT"],
            r["ACCOUNT_NUMBER"],
            r["COUNTRY_CD"],
            r["REGION_CD"],
        )
        for r in rows
    ]
    df = spark.createDataFrame(tuples, schema=STG_SCHEMA)
    write_delta(df, config, "sfx_billing", "stg_customer_account", mode="overwrite")


def test_parity_with_informatica_oracle(spark, infa_oracle, infa_config):
    """Exact row-for-row parity against PowerCenter emulator oracle on fixture data."""
    assert SESSION_DISABLED is False

    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings="m_SFX_STG_CUSTOMER_ACCOUNT,m_SFX_CUSTOMER_ACCOUNT",
    )

    stg_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "stg_customer_account")
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "customer_account")
    assert len(stg_rows) > 0
    assert len(oracle_rows) > 0

    _seed_stg_customer_account(spark, infa_config, stg_rows)

    metrics = run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "customer_account"))

    res = assert_parity(oracle_rows, target_rows, key_cols=["CUSTOMER_ID"])
    assert res.passed
    assert res.oracle_count == len(oracle_rows)
    assert res.target_count == len(oracle_rows)
    assert metrics["mapping"] == "m_SFX_CUSTOMER_ACCOUNT"
    assert metrics["target_table"] == "sfx_billing.customer_account"
    assert metrics["rows_inserted"] == len(oracle_rows)
    assert metrics["rows_updated"] == 0
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0


def test_upsert_and_rerun_idempotency(spark, infa_oracle, infa_config):
    """Verify rerun idempotency (DD_UPDATE path) and incremental insert+update without truncating target."""
    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings="m_SFX_STG_CUSTOMER_ACCOUNT,m_SFX_CUSTOMER_ACCOUNT",
    )

    stg_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "stg_customer_account")
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "customer_account")
    _seed_stg_customer_account(spark, infa_config, stg_rows)

    # Run 1: initial load (all DD_INSERT)
    m1 = run(spark, infa_config)
    assert m1["rows_inserted"] == len(oracle_rows)
    assert m1["rows_updated"] == 0

    # Run 2: idempotent rerun on identical staging (all DD_UPDATE)
    m2 = run(spark, infa_config)
    assert m2["rows_inserted"] == 0
    assert m2["rows_updated"] == len(oracle_rows)
    assert m2["rejected_rows"] == 0

    after_rerun = df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "customer_account"))
    assert_parity(oracle_rows, after_rerun, key_cols=["CUSTOMER_ID"])

    # Run 3: incremental batch with 1 updated account + 1 new account (existing rows must be preserved)
    updated_existing = dict(stg_rows[0])
    updated_existing["ACCOUNT_NAME"] = "Updated Account Name LLC"
    updated_existing["STATUS_CD"] = "SUSPENDED"

    new_account = {
        "CUSTOMER_ID": 999999,
        "OWNER_USER_ID": 599999,
        "ACCOUNT_NAME": "New Horizon Corp",
        "STATUS_CD": "ACTIVE",
        "CURRENCY_CD": "USD",
        "CREATED_DT": dt.date(2026, 11, 9),
        "ACCOUNT_NUMBER": "ACC-9999999",
        "COUNTRY_CD": "US",
        "REGION_CD": "US-WEST",
    }

    _seed_stg_customer_account(spark, infa_config, [updated_existing, new_account])
    m3 = run(spark, infa_config)
    assert m3["rows_inserted"] == 1
    assert m3["rows_updated"] == 1
    assert m3["rows_written"] == 2
    assert m3["rejected_rows"] == 0

    after_inc = {
        r["CUSTOMER_ID"]: r
        for r in df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "customer_account"))
    }
    assert len(after_inc) == len(oracle_rows) + 1
    assert after_inc[updated_existing["CUSTOMER_ID"]]["ACCOUNT_NAME"] == "Updated Account Name LLC"
    assert after_inc[updated_existing["CUSTOMER_ID"]]["STATUS_CD"].rstrip() == "SUSPENDED"
    assert after_inc[999999]["ACCOUNT_NAME"] == "New Horizon Corp"


def test_rejects_null_pk_and_duplicate_insert(spark, infa_config):
    """Rows with NULL CUSTOMER_ID or duplicate PK in initial insert batch are routed to rejects."""
    rows = [
        {
            "CUSTOMER_ID": 1001,
            "OWNER_USER_ID": 5001,
            "ACCOUNT_NAME": "First Valid Corp",
            "STATUS_CD": "ACTIVE",
            "CURRENCY_CD": "USD",
            "CREATED_DT": dt.date(2026, 11, 9),
            "ACCOUNT_NUMBER": "ACC-0001001",
            "COUNTRY_CD": "US",
            "REGION_CD": "US-EAST",
        },
        {
            "CUSTOMER_ID": 1001,
            "OWNER_USER_ID": 5002,
            "ACCOUNT_NAME": "Duplicate PK Corp",
            "STATUS_CD": "ACTIVE",
            "CURRENCY_CD": "USD",
            "CREATED_DT": dt.date(2026, 11, 9),
            "ACCOUNT_NUMBER": "ACC-0001002",
            "COUNTRY_CD": "US",
            "REGION_CD": "US-EAST",
        },
        {
            "CUSTOMER_ID": None,
            "OWNER_USER_ID": 5003,
            "ACCOUNT_NAME": "Null Key Corp",
            "STATUS_CD": "ACTIVE",
            "CURRENCY_CD": "USD",
            "CREATED_DT": dt.date(2026, 11, 9),
            "ACCOUNT_NUMBER": "ACC-0001003",
            "COUNTRY_CD": "US",
            "REGION_CD": "US-EAST",
        },
    ]
    _seed_stg_customer_account(spark, infa_config, rows)

    metrics = run(spark, infa_config)
    assert metrics["rows_inserted"] == 1
    assert metrics["rows_updated"] == 0
    assert metrics["rejected_rows"] == 2

    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "customer_account"))
    assert len(target_rows) == 1
    assert target_rows[0]["CUSTOMER_ID"] == 1001

    rejects = spark.read.format("delta").load(infa_config.reject_path(REJECT_NAME))
    assert rejects.count() == 2
