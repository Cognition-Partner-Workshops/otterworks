"""Parity and behavioral tests for Informatica mapping m_SFX_INVOICE_LINE."""

from __future__ import annotations

from decimal import Decimal

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_billing import m_sfx_invoice_line


def test_m_sfx_invoice_line_parity(spark, infa_oracle, infa_config):
    """Prove exact row-for-row, column-for-column parity against the PowerCenter oracle."""
    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings="m_SFX_INVOICE_LINE",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "invoice_line")
    assert len(oracle_rows) > 0

    metrics = m_sfx_invoice_line.run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "invoice_line"))

    assert metrics["mapping"] == "m_SFX_INVOICE_LINE"
    assert metrics["target_table"] == "sfx_billing.invoice_line"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    assert_parity(oracle_rows, target_rows, key_cols=["INVOICE_LINE_ID"])


def test_m_sfx_invoice_line_rerun_idempotency_and_upsert(spark, tmp_path):
    """Verify rerun idempotency, Update-else-Insert upsert semantics, NVL line_amount, and null filtering."""
    landing_root = tmp_path / "landing"
    feed_dir = landing_root / "billing" / "INVOICE_LINE"
    feed_dir.mkdir(parents=True)

    # Day 1: includes explicit LINE_AMOUNT, missing LINE_AMOUNT (derived via NVL), padded DESCRIPTION,
    # and two rows with NULL PK / NULL INVOICE_ID that FIL_INVOICE_LINE must filter out.
    (feed_dir / "20261109.psv").write_text(
        "\n".join(
            [
                "9100001|7000101|1|  Business plan - 25 seats  |25|149.00|3725.00",
                "9100002|7000101|2|Sales tax 8.25%|3|33.335|",
                "|7000101|3|Missing line id|1|10.00|10.00",
                "9100004||4|Missing invoice id|1|10.00|10.00",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing_root),
        load_date="20261109",
    )

    m1 = m_sfx_invoice_line.run(spark, cfg)
    assert m1["rows_written"] == 2
    assert m1["filtered_rows"] == 2

    rows1 = df_to_dicts(read_delta(spark, cfg, "sfx_billing", "invoice_line"))
    expected1 = [
        {
            "INVOICE_LINE_ID": 9100001,
            "INVOICE_ID": 7000101,
            "LINE_NO": 1,
            "DESCRIPTION": "Business plan - 25 seats",
            "QUANTITY": 25,
            "UNIT_PRICE": Decimal("149.00"),
            "LINE_AMOUNT": Decimal("3725.00"),
        },
        {
            "INVOICE_LINE_ID": 9100002,
            "INVOICE_ID": 7000101,
            "LINE_NO": 2,
            "DESCRIPTION": "Sales tax 8.25%",
            "QUANTITY": 3,
            "UNIT_PRICE": Decimal("33.34"),
            "LINE_AMOUNT": Decimal("100.02"),
        },
    ]
    assert_parity(expected1, rows1, key_cols=["INVOICE_LINE_ID"])

    # Rerun same day: idempotent (no duplicate rows)
    m_rerun = m_sfx_invoice_line.run(spark, cfg)
    assert m_rerun["rows_written"] == 2
    rows_rerun = df_to_dicts(read_delta(spark, cfg, "sfx_billing", "invoice_line"))
    assert_parity(expected1, rows_rerun, key_cols=["INVOICE_LINE_ID"])

    # Day 2 via $$LOAD_DATE parameter override: update 9100001, insert 9100003, keep 9100002 intact
    (feed_dir / "20261110.psv").write_text(
        "\n".join(
            [
                "9100001|7000101|1|Business plan - 30 seats|30|149.00|",
                "9100003|7000102|1|Enterprise plan - 1 seat|1|899.00|899.00",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    cfg_day2 = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing_root),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    m2 = m_sfx_invoice_line.run(spark, cfg_day2)
    assert m2["rows_written"] == 2
    assert m2["filtered_rows"] == 0

    rows2 = df_to_dicts(read_delta(spark, cfg_day2, "sfx_billing", "invoice_line"))
    expected2 = [
        {
            "INVOICE_LINE_ID": 9100001,
            "INVOICE_ID": 7000101,
            "LINE_NO": 1,
            "DESCRIPTION": "Business plan - 30 seats",
            "QUANTITY": 30,
            "UNIT_PRICE": Decimal("149.00"),
            "LINE_AMOUNT": Decimal("4470.00"),
        },
        {
            "INVOICE_LINE_ID": 9100002,
            "INVOICE_ID": 7000101,
            "LINE_NO": 2,
            "DESCRIPTION": "Sales tax 8.25%",
            "QUANTITY": 3,
            "UNIT_PRICE": Decimal("33.34"),
            "LINE_AMOUNT": Decimal("100.02"),
        },
        {
            "INVOICE_LINE_ID": 9100003,
            "INVOICE_ID": 7000102,
            "LINE_NO": 1,
            "DESCRIPTION": "Enterprise plan - 1 seat",
            "QUANTITY": 1,
            "UNIT_PRICE": Decimal("899.00"),
            "LINE_AMOUNT": Decimal("899.00"),
        },
    ]
    assert_parity(expected2, rows2, key_cols=["INVOICE_LINE_ID"])
