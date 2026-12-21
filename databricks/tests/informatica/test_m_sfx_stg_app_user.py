"""Parity and behavioral tests for m_SFX_STG_APP_USER against the PowerCenter oracle."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_content.m_sfx_stg_app_user import (
    MAPPING_NAME,
    SESSION_DISABLED,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_m_sfx_stg_app_user_parity_against_oracle(spark, infa_oracle, infa_config):
    """Prove exact row-for-row, column-for-column parity against the PowerCenter emulator."""
    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_STG_APP_USER",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], TARGET_SCHEMA, TARGET_TABLE)
    assert len(oracle_rows) > 0

    metrics = run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert metrics["mapping"] == MAPPING_NAME
    assert metrics["session_disabled"] is SESSION_DISABLED is False
    assert metrics["target_table"] == f"{TARGET_SCHEMA}.{TARGET_TABLE}"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    res = assert_parity(oracle_rows, target_rows, key_cols=["USER_ID"])
    assert res.passed
    assert res.oracle_count == res.target_count == len(oracle_rows)


def test_m_sfx_stg_app_user_truncate_idempotency(spark, infa_config):
    """Verify Truncate target table option = YES produces identical rows on rerun."""
    first_metrics = run(spark, infa_config)
    first_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    second_metrics = run(spark, infa_config)
    second_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert first_metrics["rows_written"] == second_metrics["rows_written"] == len(first_rows)
    assert_parity(first_rows, second_rows, key_cols=["USER_ID"])


def test_m_sfx_stg_app_user_param_override_and_expression_semantics(spark, tmp_path):
    """Verify $$LOAD_DATE parameter override, trimming, case folding, casting, and NULL handling."""
    landing = tmp_path / "landing" / "users" / "APP_USER"
    landing.mkdir(parents=True)
    (landing / "20261110.psv").write_text(
        "\n".join([
            "700001|  Alice Example  |  ALICE.EXAMPLE@TEST.ORG | active |2026-11-10",
            "700002|Bob Null||suspended|",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(tmp_path / "landing"),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )

    metrics = run(spark, cfg)
    assert metrics["rows_read"] == 2
    assert metrics["rows_written"] == 2

    actual = df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE))
    expected = [
        {
            "USER_ID": 700001,
            "DISPLAY_NAME": "Alice Example",
            "EMAIL": "alice.example@test.org",
            "STATUS_CD": "ACTIVE",
            "CREATED_DT": dt.date(2026, 11, 10),
        },
        {
            "USER_ID": 700002,
            "DISPLAY_NAME": "Bob Null",
            "EMAIL": None,
            "STATUS_CD": "SUSPENDED",
            "CREATED_DT": None,
        },
    ]
    assert_parity(expected, actual, key_cols=["USER_ID"])
