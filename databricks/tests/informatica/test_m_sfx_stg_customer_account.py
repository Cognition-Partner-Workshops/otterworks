"""Parity and behavioral tests for Informatica mapping m_SFX_STG_CUSTOMER_ACCOUNT."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_billing.m_sfx_stg_customer_account import (
    SESSION_DISABLED,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_parity_against_powercenter_oracle(spark, infa_oracle, infa_config):
    """Verify exact row-for-row, column-for-column parity with PowerCenter emulator."""
    assert SESSION_DISABLED is False

    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings="m_SFX_STG_CUSTOMER_ACCOUNT",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "stg_customer_account")
    assert len(oracle_rows) > 0

    metrics = run(spark, infa_config)
    target_df = read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE)
    target_rows = df_to_dicts(target_df)

    assert metrics["mapping"] == "m_SFX_STG_CUSTOMER_ACCOUNT"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    result = assert_parity(oracle_rows, target_rows, key_cols=["CUSTOMER_ID"])
    assert result.passed
    assert result.oracle_count == result.target_count == len(oracle_rows)


def test_rerun_truncate_idempotency(spark, infa_config):
    """Session has Truncate target table option = YES; rerunning overwrites without duplicating rows."""
    m1 = run(spark, infa_config)
    m2 = run(spark, infa_config)

    rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert m1["rows_written"] == m2["rows_written"] == len(rows)


def test_currency_default_override_and_trimming(spark, tmp_path):
    """Verify $$CURRENCY_DEFAULT override on NULL currency, trimming, uppercasing, and date parsing."""
    landing = tmp_path / "landing" / "billing" / "CUSTOMER_ACCOUNT"
    landing.mkdir(parents=True)
    psv = Path(landing / "20261110.psv")
    psv.write_text(
        "\n".join([
            "20001|900001|  Acme Corp  | active ||2026-11-10| acc-001 | us | us-west ",
            "20002|900002|Beta LLC|past_due| eur |2025-01-15|acc-002|DE|EU-CENTRAL",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(tmp_path / "landing"),
        load_date="20261110",
        params={"$$CURRENCY_DEFAULT": "CHF"},
    )
    metrics = run(spark, cfg)
    assert metrics["rows_written"] == 2

    actual = df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE))
    expected = [
        {
            "CUSTOMER_ID": 20001,
            "OWNER_USER_ID": 900001,
            "ACCOUNT_NAME": "Acme Corp",
            "STATUS_CD": "ACTIVE",
            "CURRENCY_CD": "CHF",
            "CREATED_DT": dt.date(2026, 11, 10),
            "ACCOUNT_NUMBER": "ACC-001",
            "COUNTRY_CD": "us",
            "REGION_CD": "us-west",
        },
        {
            "CUSTOMER_ID": 20002,
            "OWNER_USER_ID": 900002,
            "ACCOUNT_NAME": "Beta LLC",
            "STATUS_CD": "PAST_DUE",
            "CURRENCY_CD": "EUR",
            "CREATED_DT": dt.date(2025, 1, 15),
            "ACCOUNT_NUMBER": "ACC-002",
            "COUNTRY_CD": "DE",
            "REGION_CD": "EU-CENTRAL",
        },
    ]
    assert_parity(expected, actual, key_cols=["CUSTOMER_ID"])
