"""Parity and behavioral tests for Informatica mapping m_SFX_PAYMENT."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_billing import m_sfx_payment


def test_m_sfx_payment_oracle_parity(spark, infa_oracle, infa_config):
    infa_oracle["run_workflow"]("SFX_BILLING", "wf_SFX_BILLING_DAILY", mappings="m_SFX_PAYMENT")
    oracle_rows = read_pg_table(infa_oracle["conn"], "SFX_BILLING", "PAYMENT")
    assert len(oracle_rows) > 0

    metrics = m_sfx_payment.run(spark, infa_config)
    target_df = read_delta(spark, infa_config, "SFX_BILLING", "PAYMENT")
    target_rows = df_to_dicts(target_df)

    assert metrics["mapping"] == "m_SFX_PAYMENT"
    assert metrics["target_table"] == "SFX_BILLING.PAYMENT"
    assert metrics["session_disabled"] is False
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    assert_parity(oracle_rows, target_rows, key_cols=["PAYMENT_ID"])


def test_m_sfx_payment_rerun_idempotency_and_upsert(spark, tmp_path):
    landing_dir = tmp_path / "landing"
    payment_dir = landing_dir / "billing" / "PAYMENT"
    payment_dir.mkdir(parents=True, exist_ok=True)

    day1_psv = payment_dir / "20261109.psv"
    day1_psv.write_text(
        "\n".join([
            "1001|5001|2001|2026-11-01|125.50| card | PAY-1001 ",
            "1002|5002|2002|2026-11-02|0.00|sepa_dd|PAY-1002",
            "|5003|2003|2026-11-03|45.00|ACH|PAY-NULL-ID",
            "1004|5004|2004|2026-11-04||WIRE|PAY-NULL-AMT",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg_day1 = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing_dir),
        load_date="20261109",
    )

    m1 = m_sfx_payment.run(spark, cfg_day1)
    assert m1["rows_written"] == 2
    rows_after_run1 = df_to_dicts(read_delta(spark, cfg_day1, "SFX_BILLING", "PAYMENT"))

    # Rerun same batch -> idempotent (no duplicate rows, no truncation loss).
    m2 = m_sfx_payment.run(spark, cfg_day1)
    assert m2["rows_written"] == 2
    rows_after_run2 = df_to_dicts(read_delta(spark, cfg_day1, "SFX_BILLING", "PAYMENT"))
    assert_parity(rows_after_run1, rows_after_run2, key_cols=["PAYMENT_ID"])

    # Day 2: update existing PAYMENT_ID=1001, insert new PAYMENT_ID=1003, keep untouched 1002.
    day2_psv = payment_dir / "20261110.psv"
    day2_psv.write_text(
        "\n".join([
            "1001|5001|2001|2026-11-01|150.125|ach|PAY-1001-REV",
            "1003|5005|2005|2026-11-10|88.40|paypal|PAY-1003",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg_day2 = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing_dir),
        load_date="20261110",
    )
    m3 = m_sfx_payment.run(spark, cfg_day2)
    assert m3["rows_written"] == 2
    assert m3["total_target_rows"] == 3

    final_rows = df_to_dicts(read_delta(spark, cfg_day2, "SFX_BILLING", "PAYMENT"))
    expected = [
        {
            "PAYMENT_ID": 1001,
            "INVOICE_ID": 5001,
            "CUSTOMER_ID": 2001,
            "PAYMENT_DT": dt.date(2026, 11, 1),
            "AMOUNT": Decimal("150.13"),  # HALF_UP rounding on 150.125
            "METHOD_CD": "ACH",
            "PAYMENT_REFERENCE": "PAY-1001-REV",
        },
        {
            "PAYMENT_ID": 1002,
            "INVOICE_ID": 5002,
            "CUSTOMER_ID": 2002,
            "PAYMENT_DT": dt.date(2026, 11, 2),
            "AMOUNT": Decimal("0.00"),
            "METHOD_CD": "SEPA_DD",
            "PAYMENT_REFERENCE": "PAY-1002",
        },
        {
            "PAYMENT_ID": 1003,
            "INVOICE_ID": 5005,
            "CUSTOMER_ID": 2005,
            "PAYMENT_DT": dt.date(2026, 11, 10),
            "AMOUNT": Decimal("88.40"),
            "METHOD_CD": "PAYPAL",
            "PAYMENT_REFERENCE": "PAY-1003",
        },
    ]
    assert_parity(expected, final_rows, key_cols=["PAYMENT_ID"])


def test_m_sfx_payment_load_date_param_override(spark, tmp_path):
    landing_dir = tmp_path / "landing"
    payment_dir = landing_dir / "billing" / "PAYMENT"
    payment_dir.mkdir(parents=True, exist_ok=True)
    (payment_dir / "20261201.psv").write_text(
        "9001|7001|3001|2026-12-01|10.00|wire|PAY-9001\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing_dir),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261201"},
    )
    metrics = m_sfx_payment.run(spark, cfg)
    assert metrics["rows_written"] == 1
    rows = df_to_dicts(read_delta(spark, cfg, "SFX_BILLING", "PAYMENT"))
    assert len(rows) == 1
    assert rows[0]["PAYMENT_ID"] == 9001
    assert rows[0]["METHOD_CD"] == "WIRE"
