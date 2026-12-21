"""Parity and behavioral tests for m_SFX_GL_JOURNAL_LINE (SFX_BILLING / wf_SFX_BILLING_DAILY)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from pyspark.sql.types import (
    DateType,
    DecimalType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import (
    PipelineConfig,
    read_delta,
    seed_gl_accounts,
    write_delta,
)
from databricks.pipelines.informatica.sfx_billing.m_sfx_gl_journal_line import (
    SEQ_INITIAL_VALUE,
    run,
)

STG_INVOICE_HDR_SCHEMA = StructType([
    StructField("INVOICE_ID", LongType(), True),
    StructField("CUSTOMER_ID", LongType(), True),
    StructField("SUBSCRIPTION_ID", LongType(), True),
    StructField("INVOICE_DT", DateType(), True),
    StructField("BILL_DT", DateType(), True),
    StructField("PERIOD_START_DT", DateType(), True),
    StructField("CURRENCY_CD", StringType(), True),
    StructField("TOTAL_AMOUNT", DecimalType(14, 2), True),
    StructField("INVOICE_NUMBER", StringType(), True),
    StructField("TAX_RATE_ID", LongType(), True),
    StructField("SUBTOTAL_AMOUNT", DecimalType(14, 2), True),
    StructField("TAX_AMOUNT", DecimalType(14, 2), True),
    StructField("INVOICE_PERIOD", StringType(), True),
    StructField("PERIOD_KEY", IntegerType(), True),
    StructField("PRIOR_PERIOD_END_DT", DateType(), True),
    StructField("INVOICE_MONTH", IntegerType(), True),
    StructField("PERIOD_CLOSED_CD", StringType(), True),
    StructField("CURRENCY_CONTROL_TOTAL", DecimalType(14, 2), True),
])

GL_ACCOUNT_SCHEMA = StructType([
    StructField("GL_ACCOUNT_ID", LongType(), False),
    StructField("ACCOUNT_NUMBER", StringType(), True),
    StructField("ACCOUNT_NAME", StringType(), True),
    StructField("ACCOUNT_TYPE", StringType(), True),
    StructField("NORMAL_BALANCE", StringType(), True),
])

GL_JOURNAL_LINE_SCHEMA = StructType([
    StructField("JOURNAL_LINE_ID", LongType(), False),
    StructField("INVOICE_ID", LongType(), True),
    StructField("CREDIT_NOTE_ID", LongType(), True),
    StructField("GL_ACCOUNT_ID", LongType(), True),
    StructField("POSTING_DT", DateType(), True),
    StructField("CURRENCY_CD", StringType(), True),
    StructField("DEBIT_AMOUNT", DecimalType(14, 2), True),
    StructField("CREDIT_AMOUNT", DecimalType(14, 2), True),
    StructField("DESCRIPTION", StringType(), True),
])


def _seed_upstream_from_oracle(spark, infa_oracle, infa_config: PipelineConfig) -> None:
    stg_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "stg_invoice_hdr")
    gl_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "gl_account")

    stg_df = spark.createDataFrame(
        [tuple(r[f.name] for f in STG_INVOICE_HDR_SCHEMA.fields) for r in stg_rows],
        schema=STG_INVOICE_HDR_SCHEMA,
    ).coalesce(1)
    gl_df = spark.createDataFrame(
        [tuple(r[f.name] for f in GL_ACCOUNT_SCHEMA.fields) for r in gl_rows],
        schema=GL_ACCOUNT_SCHEMA,
    ).coalesce(1)

    write_delta(stg_df, infa_config, "sfx_billing", "stg_invoice_hdr", mode="overwrite")
    write_delta(gl_df, infa_config, "sfx_billing", "gl_account", mode="overwrite")


def test_parity_against_powercenter_oracle(spark, infa_oracle, infa_config):
    infa_oracle["run_workflow"]("SFX_BILLING", "wf_SFX_BILLING_DAILY")
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "gl_journal_line")
    assert len(oracle_rows) > 0

    _seed_upstream_from_oracle(spark, infa_oracle, infa_config)
    metrics = run(spark, infa_config)

    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "gl_journal_line"))
    assert_parity(oracle_rows, target_rows, key_cols=["JOURNAL_LINE_ID"])

    assert metrics["mapping"] == "m_SFX_GL_JOURNAL_LINE"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0
    assert metrics["sequence_start"] == SEQ_INITIAL_VALUE
    assert metrics["sequence_next"] == SEQ_INITIAL_VALUE + len(oracle_rows)

    total_debits = sum(r["DEBIT_AMOUNT"] for r in target_rows)
    total_credits = sum(r["CREDIT_AMOUNT"] for r in target_rows)
    assert total_debits == total_credits


def test_rerun_pre_sql_idempotency_and_sequence_continuity(spark, infa_oracle, infa_config):
    infa_oracle["run_workflow"]("SFX_BILLING", "wf_SFX_BILLING_DAILY")
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_billing", "gl_journal_line")
    _seed_upstream_from_oracle(spark, infa_oracle, infa_config)

    m1 = run(spark, infa_config)
    assert m1["rows_written"] == len(oracle_rows)

    # Insert a credit-note journal line sharing an INVOICE_ID; Pre-SQL must preserve it.
    sample_invoice_id = oracle_rows[0]["INVOICE_ID"]
    credit_note_row = spark.createDataFrame(
        [
            (
                9000000000001,
                sample_invoice_id,
                555001,
                2300,
                dt.date(2026, 11, 9),
                "USD",
                Decimal("10.00"),
                Decimal("0.00"),
                "Credit note preservation check",
            )
        ],
        schema=GL_JOURNAL_LINE_SCHEMA,
    )
    write_delta(credit_note_row, infa_config, "sfx_billing", "gl_journal_line", mode="append")

    # Second run must delete prior invoice-originated lines, preserve credit-note line,
    # and advance SEQ_GL_JOURNAL_LINE continuously.
    m2 = run(spark, infa_config)
    assert m2["rows_written"] == len(oracle_rows)
    assert m2["sequence_start"] == SEQ_INITIAL_VALUE + len(oracle_rows)
    assert m2["sequence_next"] == SEQ_INITIAL_VALUE + 2 * len(oracle_rows)

    all_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_billing", "gl_journal_line"))
    credit_note_rows = [r for r in all_rows if r["CREDIT_NOTE_ID"] is not None]
    invoice_rows = [r for r in all_rows if r["CREDIT_NOTE_ID"] is None]

    assert len(credit_note_rows) == 1
    assert credit_note_rows[0]["CREDIT_NOTE_ID"] == 555001
    assert len(invoice_rows) == len(oracle_rows)

    # Business columns match oracle identically; JOURNAL_LINE_IDs shifted by len(oracle_rows).
    assert_parity(
        oracle_rows,
        invoice_rows,
        key_cols=["INVOICE_ID", "GL_ACCOUNT_ID"],
        ignore_cols={"JOURNAL_LINE_ID"},
    )
    assert min(r["JOURNAL_LINE_ID"] for r in invoice_rows) == SEQ_INITIAL_VALUE + len(oracle_rows)


def test_null_tax_parameter_override_zero_filter_and_null_concat(spark, tmp_path):
    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        params={"$$SALES_TAX_RATE": "0.10"},
    )
    seed_gl_accounts(spark, cfg)

    rows = [
        # NULL TAX_AMOUNT -> computed via $$SALES_TAX_RATE=0.10: ROUND(110 * 0.10 / 1.10, 2) = 10.00
        (1, 10, 100, dt.date(2026, 11, 9), None, None, " usd ", Decimal("110.00"), "INV-001", 1, Decimal("100.00"), None, None, None, None, None, None, None),
        # TAX_AMOUNT = 0 -> TAX_CREDIT router condition FALSE (only AR + Revenue lines)
        (2, 10, 100, dt.date(2026, 11, 9), None, None, "eur", Decimal("50.00"), None, 1, Decimal("50.00"), Decimal("0.00"), None, None, None, None, None, None),
        # TOTAL_AMOUNT = 0 -> filtered out by FIL_POSTABLE
        (3, 10, 100, dt.date(2026, 11, 9), None, None, "USD", Decimal("0.00"), "INV-003", 1, Decimal("0.00"), Decimal("0.00"), None, None, None, None, None, None),
        # TOTAL_AMOUNT IS NULL -> filtered out by FIL_POSTABLE
        (4, 10, 100, dt.date(2026, 11, 9), None, None, "USD", None, "INV-004", 1, None, None, None, None, None, None, None, None),
    ]
    stg_df = spark.createDataFrame(rows, schema=STG_INVOICE_HDR_SCHEMA).coalesce(1)
    write_delta(stg_df, cfg, "sfx_billing", "stg_invoice_hdr", mode="overwrite")

    metrics = run(spark, cfg)
    assert metrics["rows_written"] == 5

    out = df_to_dicts(read_delta(spark, cfg, "sfx_billing", "gl_journal_line"))
    by_key = {(r["INVOICE_ID"], r["GL_ACCOUNT_ID"]): r for r in out}

    assert set(by_key.keys()) == {(1, 1200), (1, 2300), (1, 2200), (2, 1200), (2, 2300)}
    assert by_key[(1, 1200)]["DEBIT_AMOUNT"] == Decimal("110.00")
    assert by_key[(1, 1200)]["CURRENCY_CD"] == "USD"
    assert by_key[(1, 2300)]["CREDIT_AMOUNT"] == Decimal("100.00")
    assert by_key[(1, 2200)]["CREDIT_AMOUNT"] == Decimal("10.00")
    # PowerCenter || treats NULL INVOICE_NUMBER as empty string
    assert by_key[(2, 1200)]["DESCRIPTION"] == "Accounts receivable "
    assert by_key[(2, 2300)]["DESCRIPTION"] == "Deferred revenue "
    assert by_key[(2, 1200)]["CURRENCY_CD"] == "EUR"
