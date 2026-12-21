"""Parity and behavioral tests for Informatica mapping m_SFX_AUDIT_EVENT."""

from __future__ import annotations

import datetime as dt

from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import read_delta, write_delta
from databricks.pipelines.informatica.sfx_audit import m_sfx_audit_event

STG_AUDIT_EVENT_SCHEMA = StructType(
    [
        StructField("EVENT_ID", LongType(), True),
        StructField("ACTOR_USER_ID", LongType(), True),
        StructField("DOCUMENT_ID", LongType(), True),
        StructField("CUSTOMER_ID", LongType(), True),
        StructField("EVENT_TS", TimestampType(), True),
        StructField("EVENT_TYPE", StringType(), True),
        StructField("DETAILS", StringType(), True),
    ]
)


def _seed_stg_from_pg(spark, infa_config, conn) -> list[dict]:
    stg_rows = read_pg_table(conn, "sfx_audit", "stg_audit_event")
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
        for r in stg_rows
    ]
    stg_df = spark.createDataFrame(tuples, schema=STG_AUDIT_EVENT_SCHEMA)
    write_delta(stg_df, infa_config, "sfx_audit", "stg_audit_event", mode="overwrite")
    return stg_rows


def test_m_sfx_audit_event_parity(spark, infa_oracle, infa_config):
    """Prove exact row-for-row parity against the PowerCenter emulator oracle."""
    infa_oracle["run_workflow"](
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        mappings="m_SFX_STG_AUDIT_EVENT,m_SFX_AUDIT_EVENT",
    )

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_event")
    assert len(oracle_rows) > 0

    _seed_stg_from_pg(spark, infa_config, infa_oracle["conn"])
    metrics = m_sfx_audit_event.run(spark, infa_config)

    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event"))
    res = assert_parity(oracle_rows, target_rows, key_cols=["EVENT_ID"])

    assert res.passed
    assert res.oracle_count == res.target_count == len(oracle_rows)
    assert metrics["mapping"] == "m_SFX_AUDIT_EVENT"
    assert metrics["target_table"] == "sfx_audit.audit_event"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0
    assert metrics["session_disabled"] is False


def test_m_sfx_audit_event_upsert_and_idempotency(spark, infa_config):
    """Verify Update-else-Insert semantics without truncating existing rows, plus rerun idempotency."""
    ts1 = dt.datetime(2026, 11, 9, 10, 0, 0)
    ts2 = dt.datetime(2026, 11, 9, 11, 0, 0)

    batch1 = spark.createDataFrame(
        [
            (101, 5001, 2001, 1001, ts1, " doc_view ", "Initial view"),
            (102, 5002, None, 1002, ts1, "login", ""),
        ],
        schema=STG_AUDIT_EVENT_SCHEMA,
    )
    write_delta(batch1, infa_config, "sfx_audit", "stg_audit_event", mode="overwrite")
    m1 = m_sfx_audit_event.run(spark, infa_config)
    assert m1["rows_written"] == 2

    # Idempotent rerun of the same batch
    m1_rerun = m_sfx_audit_event.run(spark, infa_config)
    assert m1_rerun["rows_written"] == 2
    after_rerun = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event"))
    assert len(after_rerun) == 2

    # Second batch updates EVENT_ID=102, inserts EVENT_ID=103, leaves EVENT_ID=101 untouched
    batch2 = spark.createDataFrame(
        [
            (102, 5002, 2099, 1002, ts2, "doc_edit", "Updated details"),
            (103, 5003, 0, -5, ts2, "api_token", None),
        ],
        schema=STG_AUDIT_EVENT_SCHEMA,
    )
    write_delta(batch2, infa_config, "sfx_audit", "stg_audit_event", mode="overwrite")
    m2 = m_sfx_audit_event.run(spark, infa_config)
    assert m2["rows_written"] == 2

    actual = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event"))
    expected = [
        {
            "EVENT_ID": 101,
            "ACTOR_USER_ID": 5001,
            "DOCUMENT_ID": 2001,
            "CUSTOMER_ID": 1001,
            "EVENT_TS": ts1,
            "EVENT_TYPE": "DOC_VIEW",
            "DETAILS": "Initial view",
        },
        {
            "EVENT_ID": 102,
            "ACTOR_USER_ID": 5002,
            "DOCUMENT_ID": 2099,
            "CUSTOMER_ID": 1002,
            "EVENT_TS": ts2,
            "EVENT_TYPE": "DOC_EDIT",
            "DETAILS": "Updated details",
        },
        {
            "EVENT_ID": 103,
            "ACTOR_USER_ID": 5003,
            "DOCUMENT_ID": 0,
            "CUSTOMER_ID": 0,
            "EVENT_TS": ts2,
            "EVENT_TYPE": "API_TOKEN",
            "DETAILS": "API_TOKEN by user 5003",
        },
    ]
    assert_parity(expected, actual, key_cols=["EVENT_ID"])


def test_m_sfx_audit_event_null_concat_truncation_and_rejects(spark, infa_config):
    """Verify PowerCenter || null handling, 2-arg IIF defaults, precision truncation, and NULL PK rejects."""
    ts = dt.datetime(2026, 11, 9, 12, 30, 0)
    long_details = "x" * 200
    batch = spark.createDataFrame(
        [
            # NULL ACTOR_USER_ID + blank DETAILS -> `||` treats NULL as empty string
            (201, None, None, None, ts, "  doc_share  ", "   "),
            # Over-length EVENT_TYPE (>12) and DETAILS (>160) -> truncated to port precision
            (202, 5010, 2010, 1010, ts, "very_long_event_type_name", long_details),
            # NULL EVENT_ID (PK NOTNULL) -> rejected to audit_event1.bad
            (None, 5011, 2011, 1011, ts, "doc_view", "Bad PK row"),
        ],
        schema=STG_AUDIT_EVENT_SCHEMA,
    )
    write_delta(batch, infa_config, "sfx_audit", "stg_audit_event", mode="overwrite")
    metrics = m_sfx_audit_event.run(spark, infa_config)

    assert metrics["rows_written"] == 2
    assert metrics["rejected_rows"] == 1

    actual = {
        r["EVENT_ID"]: r
        for r in df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event"))
    }
    assert set(actual.keys()) == {201, 202}

    assert actual[201]["DOCUMENT_ID"] == 0
    assert actual[201]["CUSTOMER_ID"] == 0
    assert actual[201]["EVENT_TYPE"] == "DOC_SHARE"
    assert actual[201]["DETAILS"] == "DOC_SHARE by user "

    assert actual[202]["EVENT_TYPE"] == "VERY_LONG_EV"
    assert len(actual[202]["DETAILS"]) == 160
    assert actual[202]["DETAILS"] == "x" * 160

    rejects = df_to_dicts(spark.read.format("delta").load(infa_config.reject_path("audit_event1.bad")))
    assert len(rejects) == 1
    assert rejects[0]["EVENT_ID"] is None
    assert rejects[0]["ACTOR_USER_ID"] == 5011
