"""Parity and behavioral tests for m_SFX_AUDIT_EVENT_ARCHIVE against the PowerCenter oracle."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta, write_delta
from databricks.pipelines.informatica.sfx_audit.m_sfx_audit_event_archive import (
    DEFAULT_ARCHIVE_DAYS,
    MAPPING_NAME,
    SESSION_DISABLED,
    run,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
INFA_ESTATE = REPO_ROOT / "etl" / "informatica"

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


def _seed_audit_event_delta(spark, config: PipelineConfig, conn) -> list[dict]:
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
    write_delta(df, config, "sfx_audit", "audit_event", mode="overwrite")
    return rows


def _insert_aged_events(conn) -> None:
    today = dt.datetime.now(dt.timezone.utc).date()
    d_3000 = dt.datetime.combine(today - dt.timedelta(days=3000), dt.time(10, 15, 0))
    d_2800 = dt.datetime.combine(today - dt.timedelta(days=2800), dt.time(14, 30, 45))
    d_2556_edge = dt.datetime.combine(today - dt.timedelta(days=2556), dt.time(23, 59, 59))
    d_2555_boundary = dt.datetime.combine(today - dt.timedelta(days=2555), dt.time(0, 0, 0))
    d_1000 = dt.datetime.combine(today - dt.timedelta(days=1000), dt.time(8, 0, 0))
    d_800 = dt.datetime.combine(today - dt.timedelta(days=800), dt.time(12, 0, 0))

    synthetic_rows = [
        (90000001, 500001, 2000001, 10001, d_3000, "DOC_VIEW", "Aged 3000d standard row"),
        (90000002, None, 2000002, 10002, d_2800, "DOC_SHARE", None),
        (90000003, 500003, None, 10003, d_2556_edge, "LOGIN", "Edge just before 2555d cutoff"),
        (90000004, 500004, 2000004, 10004, d_2555_boundary, "DOC_EDIT", "Exact 2555d boundary excluded"),
        (90000005, 500005, 2000005, 10005, d_1000, "API_TOKEN", "Aged 1000d excluded at 2555d, included at 730d"),
        (90000006, 500006, 2000006, 10006, d_800, "PERM_CHANGE", "Aged 800d excluded at 2555d, included at 730d"),
        (90000007, 500007, 2000007, 10007, None, "DOC_VIEW", "Null EVENT_TS excluded"),
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO SFX_AUDIT.AUDIT_EVENT
                (EVENT_ID, ACTOR_USER_ID, DOCUMENT_ID, CUSTOMER_ID, EVENT_TS, EVENT_TYPE, DETAILS)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            synthetic_rows,
        )


def _run_oracle_archive_session(param_files: list[str], run_id: int = 900001):
    from runner.repo import Repository
    from runner.workflow import Integration

    repo = Repository(str(INFA_ESTATE / "repository"))
    status, record, _ = Integration(repo, param_files).run_session(
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        "s_m_SFX_AUDIT_EVENT_ARCHIVE",
        run_id,
    )
    assert status == "SUCCEEDED", f"Oracle session failed: {record}"
    return record


def test_fixture_workflow_parity_and_disabled_metadata(spark, infa_oracle, infa_config):
    assert SESSION_DISABLED is True
    assert DEFAULT_ARCHIVE_DAYS == 2555

    status, _ = infa_oracle["run_workflow"]("SFX_AUDIT", "wf_SFX_AUDIT_DAILY")
    assert status == "SUCCEEDED"

    _seed_audit_event_delta(spark, infa_config, infa_oracle["conn"])

    metrics = run(spark, infa_config)
    assert metrics["mapping"] == MAPPING_NAME
    assert metrics["session_disabled"] is True
    assert metrics["archive_days"] == 2555
    assert metrics["rows_written"] == 0
    assert metrics["rejected_rows"] == 0

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_event_archive")
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event_archive"))
    assert len(oracle_rows) == 0
    assert_parity(oracle_rows, target_rows, key_cols=["ARCHIVE_ID"])


def test_aged_events_direct_oracle_parity(spark, infa_oracle, infa_config):
    status, _ = infa_oracle["run_workflow"]("SFX_AUDIT", "wf_SFX_AUDIT_DAILY")
    assert status == "SUCCEEDED"

    _insert_aged_events(infa_oracle["conn"])
    _seed_audit_event_delta(spark, infa_config, infa_oracle["conn"])

    default_par = [str(INFA_ESTATE / "params" / "sfx_d1110_daily.par")]
    _run_oracle_archive_session(default_par, run_id=900001)

    metrics = run(spark, infa_config)
    assert metrics["rows_written"] == 3
    assert metrics["rejected_rows"] == 0

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_event_archive")
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event_archive"))
    assert len(oracle_rows) == 3
    assert_parity(oracle_rows, target_rows, key_cols=["ARCHIVE_ID"])


def test_sequence_continuity_and_append_across_runs(spark, infa_oracle, infa_config):
    _insert_aged_events(infa_oracle["conn"])
    _seed_audit_event_delta(spark, infa_config, infa_oracle["conn"])

    default_par = [str(INFA_ESTATE / "params" / "sfx_d1110_daily.par")]
    _run_oracle_archive_session(default_par, run_id=900011)
    _run_oracle_archive_session(default_par, run_id=900012)

    m1 = run(spark, infa_config)
    m2 = run(spark, infa_config)
    assert m1["rows_written"] == 3
    assert m2["rows_written"] == 3

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_event_archive")
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_audit", "audit_event_archive"))
    assert len(oracle_rows) == 6
    assert sorted(r["ARCHIVE_ID"] for r in target_rows) == [1, 2, 3, 4, 5, 6]
    assert_parity(oracle_rows, target_rows, key_cols=["ARCHIVE_ID"])


def test_archive_days_parameter_override(spark, infa_oracle, tmp_path):
    _insert_aged_events(infa_oracle["conn"])

    par_730 = tmp_path / "override_730.par"
    par_730.write_text(
        "[Global]\n"
        "$DBConnection_SRC=TD_SFX_EDW\n"
        "$DBConnection_TGT=TD_SFX_EDW\n"
        "[SFX_AUDIT.WF:wf_SFX_AUDIT_DAILY.ST:s_m_SFX_AUDIT_EVENT_ARCHIVE]\n"
        "$$ARCHIVE_DAYS=730\n",
        encoding="utf-8",
    )
    _run_oracle_archive_session([str(par_730)], run_id=900021)

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta_730"),
        landing_dir=infa_oracle["landing_dir"],
        load_date="20261109",
        params={"$$ARCHIVE_DAYS": "730"},
    )
    _seed_audit_event_delta(spark, cfg, infa_oracle["conn"])

    metrics = run(spark, cfg)
    assert metrics["archive_days"] == 730
    assert metrics["rows_written"] == 6

    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "audit_event_archive")
    target_rows = df_to_dicts(read_delta(spark, cfg, "sfx_audit", "audit_event_archive"))
    assert len(oracle_rows) == 6
    assert_parity(oracle_rows, target_rows, key_cols=["ARCHIVE_ID"])
