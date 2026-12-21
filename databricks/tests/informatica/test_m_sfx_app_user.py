"""Parity and behavioral tests for Databricks port of Informatica mapping m_SFX_APP_USER."""

from __future__ import annotations

import datetime as dt

from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta, write_delta
from databricks.pipelines.informatica.sfx_content.m_sfx_app_user import (
    REJECT_NAME,
    SESSION_DISABLED,
    SOURCE_SCHEMA,
    SOURCE_TABLE,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)

STG_APP_USER_SCHEMA = StructType([
    StructField("USER_ID", LongType(), True),
    StructField("DISPLAY_NAME", StringType(), True),
    StructField("EMAIL", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
])


def _seed_stg_app_user_from_pg(spark, conn, config: PipelineConfig) -> list[dict]:
    stg_rows = read_pg_table(conn, "SFX_USERS", "STG_APP_USER")
    tuples = [
        (
            r["USER_ID"],
            r["DISPLAY_NAME"],
            r["EMAIL"],
            r["STATUS_CD"],
            r["CREATED_DT"],
        )
        for r in stg_rows
    ]
    df = spark.createDataFrame(tuples, schema=STG_APP_USER_SCHEMA)
    write_delta(df, config, SOURCE_SCHEMA, SOURCE_TABLE, mode="overwrite")
    return stg_rows


def test_m_sfx_app_user_parity_against_oracle(spark, infa_oracle, infa_config):
    assert SESSION_DISABLED is False

    # Run legacy PowerCenter oracle for staging + m_SFX_APP_USER
    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_STG_APP_USER,m_SFX_APP_USER",
    )

    # Seed upstream staging Delta table from oracle PostgreSQL so this test is standalone
    stg_rows = _seed_stg_app_user_from_pg(spark, infa_oracle["conn"], infa_config)
    assert len(stg_rows) > 0

    metrics = run(spark, infa_config)

    oracle_rows = read_pg_table(infa_oracle["conn"], "SFX_USERS", "APP_USER")
    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    res = assert_parity(oracle_rows, target_rows, key_cols=["USER_ID"])
    assert res.oracle_count == len(oracle_rows)
    assert res.target_count == len(oracle_rows)
    assert metrics["mapping"] == "m_SFX_APP_USER"
    assert metrics["rows_read"] == len(stg_rows)
    assert metrics["rows_inserted"] == len(oracle_rows)
    assert metrics["rows_updated"] == 0
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0


def test_m_sfx_app_user_rerun_upsert_and_idempotency(spark, infa_oracle, infa_config):
    # Initial load via oracle + Databricks pipeline
    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_STG_APP_USER,m_SFX_APP_USER",
    )
    _seed_stg_app_user_from_pg(spark, infa_oracle["conn"], infa_config)
    first_metrics = run(spark, infa_config)

    # Rerun with identical staging data -> all rows hit LKP_APP_USER (DD_UPDATE) and result is idempotent
    rerun_metrics = run(spark, infa_config)
    assert rerun_metrics["rows_inserted"] == 0
    assert rerun_metrics["rows_updated"] == first_metrics["rows_inserted"]

    oracle_rows_initial = read_pg_table(infa_oracle["conn"], "SFX_USERS", "APP_USER")
    target_rows_rerun = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert_parity(oracle_rows_initial, target_rows_rerun, key_cols=["USER_ID"])

    # Prepare an incremental delta batch: 1 updated existing user + 1 brand-new user
    existing_user_id = oracle_rows_initial[0]["USER_ID"]
    new_user_id = max(r["USER_ID"] for r in oracle_rows_initial) + 100
    delta_rows = [
        (existing_user_id, "Updated User Name", "updated@example.com", "SUSPENDED", dt.date(2026, 11, 9)),
        (new_user_id, "Brand New User", "brand.new@example.com", "ACTIVE", dt.date(2026, 11, 9)),
    ]

    conn = infa_oracle["conn"]
    conn.execute("DELETE FROM SFX_USERS.STG_APP_USER")
    for row in delta_rows:
        conn.execute(
            "INSERT INTO SFX_USERS.STG_APP_USER (USER_ID, DISPLAY_NAME, EMAIL, STATUS_CD, CREATED_DT) "
            "VALUES (%s, %s, %s, %s, %s)",
            row,
        )

    # Run only m_SFX_APP_USER in the oracle so STG_APP_USER is not overwritten by m_SFX_STG_APP_USER
    from runner.repo import Repository
    from runner.workflow import Integration

    from databricks.tests.conftest import INFA_ESTATE

    repo = Repository(str(INFA_ESTATE / "repository"))
    params = [str(INFA_ESTATE / "params" / "sfx_d1110_daily.par")]
    Integration(
        repo,
        params,
        pmrootdir=infa_oracle["pmrootdir"],
        mappings={"m_SFX_APP_USER"},
    ).run_workflow("SFX_CONTENT", "wf_SFX_CONTENT_DAILY")

    # Mirror the exact same incremental staging batch in Delta and run Databricks pipeline
    _seed_stg_app_user_from_pg(spark, conn, infa_config)
    inc_metrics = run(spark, infa_config)

    assert inc_metrics["rows_inserted"] == 1
    assert inc_metrics["rows_updated"] == 1
    assert inc_metrics["rejected_rows"] == 0

    oracle_rows_after = read_pg_table(conn, "SFX_USERS", "APP_USER")
    target_rows_after = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert_parity(oracle_rows_after, target_rows_after, key_cols=["USER_ID"])
    assert len(target_rows_after) == len(oracle_rows_initial) + 1


def test_m_sfx_app_user_rejects_null_and_duplicate_insert_keys(spark, infa_config):
    rows = [
        (900001, "First Valid", "first@example.com", "ACTIVE", dt.date(2026, 11, 9)),
        (900001, "Duplicate Key", "dup@example.com", "ACTIVE", dt.date(2026, 11, 9)),
        (None, "Missing PK", "nullpk@example.com", "ACTIVE", dt.date(2026, 11, 9)),
    ]
    df = spark.createDataFrame(rows, schema=STG_APP_USER_SCHEMA).coalesce(1)
    write_delta(df, infa_config, SOURCE_SCHEMA, SOURCE_TABLE, mode="overwrite")

    metrics = run(spark, infa_config)

    assert metrics["rows_read"] == 3
    assert metrics["rows_inserted"] == 1
    assert metrics["rows_updated"] == 0
    assert metrics["rejected_rows"] == 2

    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert len(target_rows) == 1
    assert target_rows[0]["USER_ID"] == 900001
    assert target_rows[0]["DISPLAY_NAME"] == "First Valid"

    reject_df = spark.read.format("delta").load(infa_config.reject_path(REJECT_NAME))
    assert reject_df.count() == 2
