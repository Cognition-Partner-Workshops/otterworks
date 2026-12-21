"""Parity and behavioral tests for m_SFX_STG_INVOICE_HDR (SFX_BILLING)."""

from __future__ import annotations

from decimal import Decimal

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_billing.m_sfx_stg_invoice_hdr import (
    MAPPING_NAME,
    SESSION_DISABLED,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_parity_against_powercenter_oracle(spark, infa_oracle, infa_config):
    infa_oracle["run_workflow"](
        "SFX_BILLING",
        "wf_SFX_BILLING_DAILY",
        mappings=MAPPING_NAME,
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], TARGET_SCHEMA, TARGET_TABLE)
    assert len(oracle_rows) > 0

    metrics = run(spark, infa_config)
    assert metrics["mapping"] == MAPPING_NAME
    assert metrics["target_table"] == f"{TARGET_SCHEMA}.{TARGET_TABLE}"
    assert metrics["session_disabled"] is SESSION_DISABLED
    assert metrics["rejected_rows"] == 0

    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert metrics["rows_written"] == len(target_rows)

    res = assert_parity(oracle_rows, target_rows, key_cols=["INVOICE_ID"])
    assert res.passed
    assert res.oracle_count == res.target_count


def test_truncate_and_rerun_idempotency(spark, infa_config):
    first = run(spark, infa_config)
    first_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    second = run(spark, infa_config)
    second_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert first["rows_written"] == second["rows_written"] == len(first_rows)
    assert_parity(first_rows, second_rows, key_cols=["INVOICE_ID"])


def test_currency_default_override_and_expression_semantics(spark, tmp_path):
    landing_dir = tmp_path / "landing"
    feed_dir = landing_dir / "billing" / "INVOICE_HDR"
    feed_dir.mkdir(parents=True)
    # Row 1: empty CURRENCY_CD -> $$CURRENCY_DEFAULT, lowercase/padded INVOICE_NUMBER,
    #        3-decimal amounts rounded HALF_UP to scale 2, padded period/closed flags.
    # Row 2: lowercase/padded CURRENCY_CD -> trimmed + uppercased, NULL optional dates.
    (feed_dir / "20261110.psv").write_text(
        "\n".join([
            "9000001|10001|610001|2026-11-01|2026-11-02|2026-10-02||100.005| inv-lower-01 |1|92.385|7.625| 2026-11 |202611|2026-10-31|202611| Y |100.005",
            "9000002|10002|610002|2026-11-01|2026-11-02|| eur |50.10|inv-02|2|46.28|3.82|2026-11|202611||202611|N|50.10",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(landing_dir),
        load_date="20261110",
        params={"$$CURRENCY_DEFAULT": "CAD"},
    )
    metrics = run(spark, cfg)
    assert metrics["rows_written"] == 2

    rows = {
        r["INVOICE_ID"]: r
        for r in df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE))
    }

    r1 = rows[9000001]
    assert r1["CURRENCY_CD"] == "CAD"
    assert r1["INVOICE_NUMBER"] == "INV-LOWER-01"
    assert r1["TOTAL_AMOUNT"] == Decimal("100.01")
    assert r1["SUBTOTAL_AMOUNT"] == Decimal("92.39")
    assert r1["TAX_AMOUNT"] == Decimal("7.63")
    assert r1["CURRENCY_CONTROL_TOTAL"] == Decimal("100.01")
    assert r1["INVOICE_PERIOD"] == "2026-11"
    assert r1["PERIOD_CLOSED_CD"] == "Y"

    r2 = rows[9000002]
    assert r2["CURRENCY_CD"] == "EUR"
    assert r2["INVOICE_NUMBER"] == "INV-02"
    assert r2["PERIOD_START_DT"] is None
    assert r2["PRIOR_PERIOD_END_DT"] is None
