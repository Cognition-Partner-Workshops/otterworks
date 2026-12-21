"""Parity and behavior tests for m_SFX_AUDIT_DAILY_SUMMARY against PowerCenter oracle."""

from __future__ import annotations

import datetime as dt

from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta, write_delta
from databricks.pipelines.informatica.sfx_audit.m_sfx_audit_daily_summary import (
    MAPPING_NAME,
    SEQ_INITIAL_VALUE,
    SESSION_DISABLED,
    run,
)

AUDIT_EVENT_SCHEMA = StructType(
    [
        StructField("EVENT_ID", LongType(), False),
        StructField("ACTOR_USER_ID", LongType(), True),
        StructField("DOCUMENT_ID", LongType(), True),
        StructField("CUSTOMER_ID", LongType(), True),
        StructField("EVENT_TS", TimestampType(), True),
        StructField("EVENT_TYPE", StringType(), True),
        StructField("DETAILS", StringType(), True),
    ]
)


def _seed_audit_event_from_oracle(spark, config: PipelineConfig, conn) -> int:
    rows = read_pg_table(conn, "sfx_audit", "audit_event")
    tuples = [
        (
            r["EVENT_ID"],
            r["ACTOR_USER_ID"],
            r["DOCUMENT_ID"],
            r["CUSTOMER_ID"],
            r["EVENT_TS"],
            r["EVENT_TYPE"],
            r["DETAILS"],
        )
        for r in rows
    ]
    df = spark.createDataFrame(tuples, AUDIT_EVENT_SCHEMA)
    return write_delta(df, config, "sfx_audit", "audit_event", mode="overwrite")


def test_parity_against_powercenter_oracle(spark, infa_oracle, infa_config):
    """Exact row-for-row, column-for-column parity against wf_SFX_AUDIT_DAILY oracle."""
    assert SESSION_DISABLED is False

    # Run legacy PowerCenter oracle workflow for audit event staging -> load -> daily summary
    infa_oracle["run_workflow"](
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        mappings="m_SFX_STG_AUDIT_EVENT,m_SFX_AUDIT_EVENT,m_SFX_AUDIT_DAILY_SUMMARY",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_daily_summary")
    assert len(oracle_rows) == 118

    # Seed upstream SFX_AUDIT.AUDIT_EVENT Delta table from oracle PostgreSQL table
    seeded = _seed_audit_event_from_oracle(spark, infa_config, infa_oracle["conn"])
    assert seeded > 0

    # Run PySpark + Delta pipeline
    metrics = run(spark, infa_config)
    assert metrics["mapping"] == MAPPING_NAME
    assert metrics["target_table"] == "sfx_audit.audit_daily_summary"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0
    assert metrics["sequence_start"] == SEQ_INITIAL_VALUE

    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_daily_summary"))

    # Natural-key row-for-row & column-for-column parity (SUMMARY_ID is SEQ_AUDIT_SUMMARY surrogate key)
    assert_parity(
        oracle_rows,
        target_rows,
        key_cols=["SUMMARY_DT", "CUSTOMER_ID"],
        ignore_cols={"SUMMARY_ID"},
    )

    # Verify exact sequence allocation matches oracle's SEQ_AUDIT_SUMMARY range (50001..50000+N)
    oracle_ids = sorted(r["SUMMARY_ID"] for r in oracle_rows)
    target_ids = sorted(r["SUMMARY_ID"] for r in target_rows)
    expected_ids = list(range(SEQ_INITIAL_VALUE, SEQ_INITIAL_VALUE + len(oracle_rows)))
    assert oracle_ids == expected_ids
    assert target_ids == expected_ids


def test_sequence_continuity_and_append_on_rerun(spark, infa_oracle, infa_config):
    """Verify Truncate=NO append semantics and SEQ_AUDIT_SUMMARY continuity across runs."""
    infa_oracle["run_workflow"](
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        mappings="m_SFX_STG_AUDIT_EVENT,m_SFX_AUDIT_EVENT,m_SFX_AUDIT_DAILY_SUMMARY",
    )
    _seed_audit_event_from_oracle(spark, infa_config, infa_oracle["conn"])

    m1 = run(spark, infa_config)
    first_count = m1["rows_written"]
    assert first_count > 0
    assert m1["sequence_start"] == SEQ_INITIAL_VALUE

    # Second run on both oracle (just m_SFX_AUDIT_DAILY_SUMMARY) and Databricks pipeline
    infa_oracle["run_workflow"](
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        mappings="m_SFX_AUDIT_DAILY_SUMMARY",
    )
    m2 = run(spark, infa_config)
    assert m2["rows_written"] == first_count
    assert m2["sequence_start"] == SEQ_INITIAL_VALUE + first_count

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_daily_summary")
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_daily_summary"))

    assert len(target_rows) == 2 * first_count
    assert len(oracle_rows) == 2 * first_count

    expected_ids = list(range(SEQ_INITIAL_VALUE, SEQ_INITIAL_VALUE + 2 * first_count))
    assert sorted(r["SUMMARY_ID"] for r in oracle_rows) == expected_ids
    assert sorted(r["SUMMARY_ID"] for r in target_rows) == expected_ids

    assert_parity(
        oracle_rows,
        target_rows,
        key_cols=["SUMMARY_DT", "CUSTOMER_ID", "EVENT_COUNT", "EXPORT_COUNT"],
        ignore_cols={"SUMMARY_ID"},
    )


def test_null_semantics_and_char_trimming(spark, tmp_path):
    """Verify PowerCenter NULL condition=FALSE in IIF, CHAR(12) rtrim, and NULL GROUP BY key."""
    cfg = PipelineConfig(delta_root=str(tmp_path / "delta"))
    rows = [
        # CHAR(12)-padded DOC_EXPORT -> counted as export
        (1, 10, 100, 501, dt.datetime(2026, 11, 9, 8, 15, 0), "DOC_EXPORT  ", "export 1"),
        # NULL EVENT_TYPE -> IIF(NULL = 'DOC_EXPORT', 1, 0) = 0
        (2, 10, 101, 501, dt.datetime(2026, 11, 9, 23, 59, 59), None, "null type"),
        # Non-export event on same day & customer
        (3, 11, 102, 501, dt.datetime(2026, 11, 9, 12, 0, 0), "DOC_VIEW    ", "view"),
        # NULL CUSTOMER_ID forms its own group
        (4, 12, None, None, dt.datetime(2026, 11, 9, 9, 0, 0), "DOC_EXPORT  ", "no customer"),
    ]
    write_delta(
        spark.createDataFrame(rows, AUDIT_EVENT_SCHEMA),
        cfg,
        "sfx_audit",
        "audit_event",
        mode="overwrite",
    )

    metrics = run(spark, cfg)
    assert metrics["rows_written"] == 2
    actual = df_to_dicts(read_delta(spark, cfg, "sfx_audit", "audit_daily_summary"))

    expected = [
        {
            "SUMMARY_ID": 50001,
            "SUMMARY_DT": dt.date(2026, 11, 9),
            "CUSTOMER_ID": 501,
            "EVENT_COUNT": 3,
            "EXPORT_COUNT": 1,
        },
        {
            "SUMMARY_ID": 50002,
            "SUMMARY_DT": dt.date(2026, 11, 9),
            "CUSTOMER_ID": None,
            "EVENT_COUNT": 1,
            "EXPORT_COUNT": 1,
        },
    ]
    assert_parity(expected, actual, key_cols=["SUMMARY_ID"])
