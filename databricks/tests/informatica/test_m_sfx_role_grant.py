"""Parity and behavioral tests for m_SFX_ROLE_GRANT (SFX_CONTENT / wf_SFX_CONTENT_DAILY)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta, write_delta
from databricks.pipelines.informatica.sfx_content.m_sfx_role_grant import (
    REJECT_NAME,
    SESSION_DISABLED,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_m_sfx_role_grant_parity_against_oracle(spark, infa_oracle, infa_config):
    """Prove exact row-for-row, column-for-column parity with PowerCenter emulator oracle."""
    assert SESSION_DISABLED is False

    infa_oracle["run_workflow"]("SFX_CONTENT", "wf_SFX_CONTENT_DAILY", mappings="m_SFX_ROLE_GRANT")
    oracle_rows = read_pg_table(infa_oracle["conn"], TARGET_SCHEMA, TARGET_TABLE)
    assert len(oracle_rows) > 0

    metrics = run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert metrics["mapping"] == "m_SFX_ROLE_GRANT"
    assert metrics["target_table"] == f"{TARGET_SCHEMA}.{TARGET_TABLE}"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    res = assert_parity(oracle_rows, target_rows, key_cols=["GRANT_ID"])
    assert res.passed
    assert res.oracle_count == res.target_count == len(oracle_rows)

    # Verify PowerCenter precision truncation (12-char ROLE_CD) and case normalization
    by_id = {row["GRANT_ID"]: row for row in target_rows}
    assert by_id[810003]["ROLE_CD"] == "BILLING_ADMI"
    assert by_id[810004]["ROLE_CD"] == "EDITOR"


def test_m_sfx_role_grant_truncate_and_rerun_idempotency(spark, infa_config):
    """Verify Truncate target table = YES clears prior rows and reruns are idempotent."""
    stale_schema = StructType([
        StructField("GRANT_ID", LongType(), False),
        StructField("USER_ID", LongType(), True),
        StructField("ROLE_CD", StringType(), True),
        StructField("GRANTED_DT", DateType(), True),
    ])
    stale_df = spark.createDataFrame(
        [(999999, 1, "STALE", dt.date(2020, 1, 1))],
        schema=stale_schema,
    )
    write_delta(stale_df, infa_config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")

    m1 = run(spark, infa_config)
    rows1 = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert all(r["GRANT_ID"] != 999999 for r in rows1)

    m2 = run(spark, infa_config)
    rows2 = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert m1["rows_written"] == m2["rows_written"]
    assert_parity(rows1, rows2, key_cols=["GRANT_ID"])


def test_m_sfx_role_grant_load_date_override_and_rejects(spark, tmp_path):
    """Verify $$LOAD_DATE parameter override, trimming/truncation, and rejected row handling."""
    landing = tmp_path / "landing"
    src_dir = landing / "users" / "ROLE_GRANT"
    src_dir.mkdir(parents=True, exist_ok=True)
    psv = src_dir / "20261110.psv"
    psv.write_text(
        "\n".join([
            "900001|500001|  viewer  |2026-11-10",
            "900002|500002|billing_admin|2026-11-09",
            "|500003|ADMIN|2026-11-10",
            "not_a_num|500004|EDITOR|2026-11-10",
            "900005|500005|AUDITOR|not-a-date",
        ])
        + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    metrics = run(spark, cfg)
    assert metrics["rows_written"] == 2
    assert metrics["rejected_rows"] == 3

    actual = df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE))
    expected = [
        {
            "GRANT_ID": 900001,
            "USER_ID": 500001,
            "ROLE_CD": "VIEWER",
            "GRANTED_DT": dt.date(2026, 11, 10),
        },
        {
            "GRANT_ID": 900002,
            "USER_ID": 500002,
            "ROLE_CD": "BILLING_ADMI",
            "GRANTED_DT": dt.date(2026, 11, 9),
        },
    ]
    assert_parity(expected, actual, key_cols=["GRANT_ID"])

    reject_path = Path(cfg.reject_path(REJECT_NAME))
    assert (reject_path / "_delta_log").is_dir()
    rejects = spark.read.format("delta").load(str(reject_path))
    assert rejects.count() == 3
