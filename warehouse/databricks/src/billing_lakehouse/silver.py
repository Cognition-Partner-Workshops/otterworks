"""Silver layer: SCD Type 2 account history, core billing tables, monthly invoicing, GL posting, and period close."""

from __future__ import annotations

import datetime as dt

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, IntegerType, LongType

from billing_lakehouse.config import LakehouseConfig
from billing_lakehouse.schemas import ACCOUNT_HIST_BATCH_SCHEMA, ACCOUNT_HIST_SCHEMA
from billing_lakehouse.storage import (
    ensure_schemas,
    get_delta_table,
    read_delta,
    table_exists,
    write_delta,
)

OPEN_END_DATE = dt.date(9999, 12, 31)

CORE_REPLACE_TABLES = (
    "CUSTOMER_ACCOUNT",
    "PLAN_CATALOG",
    "TAX_RATE",
    "GL_ACCOUNT",
    "SUBSCRIPTION",
    "INVOICE_HDR",
    "INVOICE_LINE",
    "PAYMENT",
    "CREDIT_NOTE",
    "BILLING_ADJ",
    "USAGE_DAILY",
)


def _norm_ci(col_expr):
    """Replicate Teradata CHARACTER SET LATIN NOT CASESPECIFIC trailing-space- and case-insensitive equality."""
    return F.upper(F.trim(col_expr))


def run_silver_account_history(spark: SparkSession, cfg: LakehouseConfig) -> int:
    """Maintain SCD Type 2 customer_account_hist and watermark account_hist_batch.

    Semantics match warehouse/teradata/scripts/billing/load_account_history.bteq:
    - Refuses out-of-order loads when a strictly later business date already exists.
    - Idempotent same-day replay: deletes rows starting on run_date and re-opens rows closed on run_date.
    - Expires open rows whose status_cd or currency_cd changed (NULL-safe, case/trim-insensitive).
    - Inserts new open rows (valid_from_dt=run_date, valid_to_dt=9999-12-31) for new or changed customers.
    - Records run_date in account_hist_batch.
    """
    ensure_schemas(spark, cfg)
    run_date = cfg.run_date
    run_date_lit = F.lit(run_date).cast("date")
    open_end_lit = F.lit(OPEN_END_DATE).cast("date")

    if not table_exists(spark, cfg, "silver", "customer_account_hist"):
        empty_hist = spark.createDataFrame([], ACCOUNT_HIST_SCHEMA)
        write_delta(empty_hist, cfg, "silver", "customer_account_hist", mode="overwrite")

    if not table_exists(spark, cfg, "silver", "account_hist_batch"):
        empty_batch = spark.createDataFrame([], ACCOUNT_HIST_BATCH_SCHEMA)
        write_delta(empty_batch, cfg, "silver", "account_hist_batch", mode="overwrite")

    batch_df = read_delta(spark, cfg, "silver", "account_hist_batch")
    later_count = batch_df.filter(F.col("business_dt") > run_date_lit).count()
    if later_count > 0:
        raise ValueError(
            f"A completed later account-history business date already exists (requested {run_date})."
        )

    hist_dt = get_delta_table(spark, cfg, "silver", "customer_account_hist")

    # Reset latest day so a corrected file for run_date can be replayed cleanly.
    hist_dt.delete(F.col("valid_from_dt") == run_date_lit)
    hist_dt.update(
        condition=F.col("valid_to_dt") == run_date_lit,
        set={"valid_to_dt": open_end_lit},
    )

    stg = read_delta(spark, cfg, "bronze", "CUSTOMER_ACCOUNT").select(
        "customer_id",
        _norm_ci(F.col("status_cd")).alias("status_cd"),
        _norm_ci(F.col("currency_cd")).alias("currency_cd"),
    )

    open_rows = read_delta(spark, cfg, "silver", "customer_account_hist").filter(
        F.col("valid_to_dt") == open_end_lit
    )

    # Identify open rows whose status_cd or currency_cd changed (NULL-safe via eqNullSafe).
    changed = (
        open_rows.alias("d")
        .join(stg.alias("a"), on="customer_id", how="inner")
        .filter(
            ~_norm_ci(F.col("a.status_cd")).eqNullSafe(_norm_ci(F.col("d.status_cd")))
            | ~_norm_ci(F.col("a.currency_cd")).eqNullSafe(_norm_ci(F.col("d.currency_cd")))
        )
        .select(F.col("d.customer_id"), F.col("d.valid_from_dt"))
    )

    (
        hist_dt.alias("h")
        .merge(
            changed.alias("c"),
            "h.customer_id = c.customer_id AND h.valid_from_dt = c.valid_from_dt",
        )
        .whenMatchedUpdate(set={"valid_to_dt": run_date_lit})
        .execute()
    )

    # Insert new open versions for customers without a currently open row.
    still_open = read_delta(spark, cfg, "silver", "customer_account_hist").filter(
        F.col("valid_to_dt") == open_end_lit
    ).select("customer_id")

    to_insert = (
        stg.join(still_open, on="customer_id", how="left_anti")
        .select(
            F.col("customer_id"),
            run_date_lit.alias("valid_from_dt"),
            open_end_lit.alias("valid_to_dt"),
            F.col("status_cd"),
            F.col("currency_cd"),
        )
    )
    write_delta(to_insert, cfg, "silver", "customer_account_hist", mode="append", overwrite_schema=False)

    # Record watermark if not already present.
    already_recorded = batch_df.filter(F.col("business_dt") == run_date_lit).count() > 0
    if not already_recorded:
        new_batch = spark.createDataFrame([(run_date,)], ACCOUNT_HIST_BATCH_SCHEMA)
        write_delta(new_batch, cfg, "silver", "account_hist_batch", mode="append", overwrite_schema=False)

    return read_delta(spark, cfg, "silver", "customer_account_hist").count()


def run_silver_core_load(spark: SparkSession, cfg: LakehouseConfig) -> dict[str, int]:
    """Load core silver tables from bronze and snapshot pre-monthly-invoice currency totals.

    Matches 01_load_accounts..05_load_usage and captures the pre-monthly-invoice
    invoice_hdr state needed by mart_currency_daily (11_currency_daily.bteq).
    """
    ensure_schemas(spark, cfg)
    counts: dict[str, int] = {}

    for table_name in CORE_REPLACE_TABLES:
        df = read_delta(spark, cfg, "bronze", table_name)
        write_delta(df, cfg, "silver", table_name, mode="overwrite")
        counts[table_name] = df.count()

    # Preserve pre-monthly-invoice invoice_hdr snapshot for daily currency mart parity.
    pre_inv = read_delta(spark, cfg, "silver", "INVOICE_HDR")
    write_delta(pre_inv, cfg, "silver", "invoice_hdr_pre_monthly", mode="overwrite")

    # GL_JOURNAL_LINE: idempotently append historical posting dates not yet present.
    stg_gl = read_delta(spark, cfg, "bronze", "GL_JOURNAL_LINE")
    if not table_exists(spark, cfg, "silver", "GL_JOURNAL_LINE"):
        write_delta(stg_gl, cfg, "silver", "GL_JOURNAL_LINE", mode="overwrite")
    else:
        existing_dates = read_delta(spark, cfg, "silver", "GL_JOURNAL_LINE").select("posting_dt").distinct()
        new_gl = stg_gl.join(existing_dates, on="posting_dt", how="left_anti")
        if new_gl.count() > 0:
            write_delta(new_gl, cfg, "silver", "GL_JOURNAL_LINE", mode="append", overwrite_schema=False)
    counts["GL_JOURNAL_LINE"] = read_delta(spark, cfg, "silver", "GL_JOURNAL_LINE").count()

    return counts


def run_silver_monthly_invoice_and_close(spark: SparkSession, cfg: LakehouseConfig) -> dict[str, int]:
    """Execute P_MONTHLY_INVOICE, GL journal posting + balance guard, and period close.

    Matches:
    - warehouse/teradata/procedures/monthly_invoice.sql
    - warehouse/teradata/scripts/billing/12_invoice_monthly.bteq
    - warehouse/teradata/scripts/billing/13_period_close.bteq
    """
    run_date_lit = F.lit(cfg.run_date).cast("date")
    month_start_lit = F.lit(cfg.month_start).cast("date")
    month_end_lit = F.lit(cfg.month_end).cast("date")
    prev_start_lit = F.lit(cfg.prev_month_start).cast("date")
    prev_end_lit = F.lit(cfg.prev_month_end).cast("date")
    yyyymm_prefix = int(cfg.business_date[:6]) * 1_000_000_000_000

    inv_hdr = read_delta(spark, cfg, "silver", "INVOICE_HDR")
    inv_line = read_delta(spark, cfg, "silver", "INVOICE_LINE")
    subs = read_delta(spark, cfg, "silver", "SUBSCRIPTION")
    plans = read_delta(spark, cfg, "silver", "PLAN_CATALOG")
    tax_rates = read_delta(spark, cfg, "silver", "TAX_RATE")
    billing_adj = read_delta(spark, cfg, "silver", "BILLING_ADJ")
    credit_notes = read_delta(spark, cfg, "silver", "CREDIT_NOTE")

    # Normalize join key PLAN_CODE for Teradata NOT CASESPECIFIC semantics.
    subs_n = subs.withColumn("_plan_code_norm", _norm_ci(F.col("plan_code")))
    plans_n = plans.withColumn("_plan_code_norm", _norm_ci(F.col("plan_code")))

    # Step 0: Monthly storage billing charge (documents/10_storage_monthly.bteq).
    # Deduplicate STORAGE_USAGE_DAILY per Teradata SET TABLE semantics, post USAGE_TYPE='STORAGE'
    # to USAGE_DAILY, and insert 'Monthly storage' lines into INVOICE_LINE before P_MONTHLY_INVOICE.
    storage_usage = read_delta(spark, cfg, "bronze", "STORAGE_USAGE_DAILY").dropDuplicates()
    monthly_storage_bytes = (
        storage_usage.filter(
            (F.col("usage_dt") >= month_start_lit) & (F.col("usage_dt") < month_end_lit)
        )
        .groupBy("customer_id")
        .agg(F.sum("bytes_used").cast(LongType()).alias("bytes_used"))
    )
    min_sub_by_cust = subs.groupBy("customer_id").agg(F.min("subscription_id").alias("subscription_id"))
    storage_usage_rows = (
        monthly_storage_bytes.join(min_sub_by_cust, on="customer_id", how="inner")
        .select(
            (F.lit(10_000_000_000).cast(LongType()) + F.col("customer_id")).alias("usage_id"),
            F.col("customer_id"),
            F.col("subscription_id"),
            run_date_lit.alias("usage_dt"),
            F.col("bytes_used").alias("units"),
            F.lit("STORAGE").alias("usage_type"),
        )
    )
    base_usage = read_delta(spark, cfg, "silver", "USAGE_DAILY").filter(
        _norm_ci(F.col("usage_type")) != F.lit("STORAGE")
    )
    updated_usage = base_usage.unionByName(storage_usage_rows)
    write_delta(updated_usage, cfg, "silver", "USAGE_DAILY", mode="overwrite")

    min_inv_by_cust = inv_hdr.groupBy("customer_id").agg(F.min("invoice_id").alias("invoice_id"))
    storage_fee = F.round(
        F.col("units").cast(DecimalType(20, 4)) / F.lit(1073741824) * F.lit(0.25), 2
    ).cast(DecimalType(14, 2))
    monthly_storage_lines = (
        storage_usage_rows.join(min_inv_by_cust, on="customer_id", how="inner")
        .select(
            (F.lit(11_000_000_000).cast(LongType()) + F.col("customer_id")).alias("invoice_line_id"),
            F.col("invoice_id"),
            F.lit(900).cast(IntegerType()).alias("line_no"),
            F.lit("Monthly storage").alias("description"),
            F.lit(1).cast(IntegerType()).alias("quantity"),
            storage_fee.alias("unit_price"),
            storage_fee.alias("line_amount"),
        )
    )

    # Step 1: P_MONTHLY_INVOICE — rebuild Monthly subscription and Billing adjustment lines.
    base_lines = inv_line.filter(
        ~F.col("description").isin("Monthly storage", "Monthly subscription", "Billing adjustment")
    )

    monthly_sub_lines = (
        inv_hdr.alias("h")
        .join(subs_n.alias("s"), F.col("h.subscription_id") == F.col("s.subscription_id"), "inner")
        .join(plans_n.alias("p"), F.col("s._plan_code_norm") == F.col("p._plan_code_norm"), "inner")
        .filter(F.col("h.invoice_dt") <= run_date_lit)
        .select(
            (F.lit(300_000_000_000).cast(LongType()) + F.col("h.invoice_id")).alias("invoice_line_id"),
            F.col("h.invoice_id"),
            F.lit(100).cast(IntegerType()).alias("line_no"),
            F.lit("Monthly subscription").alias("description"),
            F.lit(1).cast(IntegerType()).alias("quantity"),
            F.col("p.monthly_fee").cast(DecimalType(14, 2)).alias("unit_price"),
            F.col("p.monthly_fee").cast(DecimalType(14, 2)).alias("line_amount"),
        )
    )

    adj_lines = (
        billing_adj.alias("a")
        .join(inv_hdr.alias("h"), F.col("a.invoice_id") == F.col("h.invoice_id"), "inner")
        .join(subs_n.alias("s"), F.col("h.subscription_id") == F.col("s.subscription_id"), "inner")
        .join(plans_n.alias("p"), F.col("s._plan_code_norm") == F.col("p._plan_code_norm"), "inner")
        .filter(F.col("h.invoice_dt") <= run_date_lit)
        .select(
            (F.lit(400_000_000_000).cast(LongType()) + F.col("a.adjustment_id")).alias("invoice_line_id"),
            F.col("a.invoice_id"),
            F.lit(200).cast(IntegerType()).alias("line_no"),
            F.lit("Billing adjustment").alias("description"),
            F.lit(1).cast(IntegerType()).alias("quantity"),
            F.col("a.amount").cast(DecimalType(14, 2)).alias("unit_price"),
            F.col("a.amount").cast(DecimalType(14, 2)).alias("line_amount"),
        )
    )

    updated_inv_line = (
        base_lines.unionByName(monthly_storage_lines)
        .unionByName(monthly_sub_lines)
        .unionByName(adj_lines)
    )
    write_delta(updated_inv_line, cfg, "silver", "INVOICE_LINE", mode="overwrite")
    inv_line_reloaded = read_delta(spark, cfg, "silver", "INVOICE_LINE")

    # Step 2: Recompute invoice_hdr subtotal, tax, total for eligible invoices (invoice_dt <= run_date).
    line_totals = (
        inv_hdr.alias("h")
        .join(subs_n.alias("s"), F.col("h.subscription_id") == F.col("s.subscription_id"), "inner")
        .join(plans_n.alias("p"), F.col("s._plan_code_norm") == F.col("p._plan_code_norm"), "inner")
        .join(tax_rates.alias("t"), F.col("h.tax_rate_id") == F.col("t.tax_rate_id"), "inner")
        .join(inv_line_reloaded.alias("l"), F.col("h.invoice_id") == F.col("l.invoice_id"), "left")
        .filter(F.col("h.invoice_dt") <= run_date_lit)
        .groupBy(F.col("h.invoice_id"))
        .agg(
            F.coalesce(F.sum(F.col("l.line_amount")), F.lit(0)).cast(DecimalType(14, 2)).alias("_new_subtotal"),
            F.round(
                F.coalesce(F.sum(F.col("l.line_amount")), F.lit(0)) * F.max(F.col("t.rate")),
                2,
            )
            .cast(DecimalType(14, 2))
            .alias("_new_tax"),
        )
        .withColumn("_new_total", (F.col("_new_subtotal") + F.col("_new_tax")).cast(DecimalType(14, 2)))
    )

    inv_with_totals = (
        inv_hdr.join(line_totals, on="invoice_id", how="left")
        .withColumn("subtotal_amount", F.coalesce(F.col("_new_subtotal"), F.col("subtotal_amount")))
        .withColumn("tax_amount", F.coalesce(F.col("_new_tax"), F.col("tax_amount")))
        .withColumn("total_amount", F.coalesce(F.col("_new_total"), F.col("total_amount")))
        .drop("_new_subtotal", "_new_tax", "_new_total")
    )

    # Currency control total partitioned by case-insensitive currency_cd.
    ccy_window = Window.partitionBy(_norm_ci(F.col("currency_cd")))
    inv_with_ctrl = inv_with_totals.withColumn(
        "currency_control_total",
        F.sum("total_amount").over(ccy_window).cast(DecimalType(14, 2)),
    )

    # Step 3: Period close (13_period_close.bteq) updates on INVOICE_HDR.
    inv_closed = (
        inv_with_ctrl.withColumn("prior_period_end_dt", F.date_sub(F.col("invoice_dt"), 1))
        .withColumn("invoice_month", F.month(F.col("invoice_dt")).cast(IntegerType()))
        .withColumn("period_key", F.date_format(F.col("period_start_dt"), "yyyyMMdd").cast(IntegerType()))
        .withColumn("invoice_period", F.date_format(F.col("invoice_dt"), "yyyy-MM"))
        .withColumn(
            "period_closed_cd",
            F.when(
                (F.col("bill_dt") >= prev_start_lit) & (F.col("bill_dt") <= prev_end_lit),
                F.lit("Y"),
            ).otherwise(F.col("period_closed_cd")),
        )
    )
    write_delta(inv_closed, cfg, "silver", "INVOICE_HDR", mode="overwrite")
    inv_final = read_delta(spark, cfg, "silver", "INVOICE_HDR")

    # Step 4: GL Journal Posting (12_invoice_monthly.bteq).
    # Replace only current-month postings [month_start, month_end); preserve older months.
    existing_gl = read_delta(spark, cfg, "silver", "GL_JOURNAL_LINE").filter(
        (F.col("posting_dt") < month_start_lit) | (F.col("posting_dt") >= month_end_lit)
    )

    inv_line_specs = spark.createDataFrame(
        [(1, 1200), (2, 4000), (3, 4100), (4, 2200)],
        ["line_no", "gl_account_id"],
    )
    inv_postings = (
        inv_final.alias("h")
        .join(subs_n.alias("s"), F.col("h.subscription_id") == F.col("s.subscription_id"), "inner")
        .join(plans_n.alias("p"), F.col("s._plan_code_norm") == F.col("p._plan_code_norm"), "inner")
        .filter(F.col("h.invoice_dt") <= run_date_lit)
        .crossJoin(inv_line_specs.alias("a"))
        .withColumn(
            "signed_amount",
            F.when(F.col("a.gl_account_id") == 1200, F.col("h.total_amount"))
            .when(F.col("a.gl_account_id") == 4000, -F.col("p.monthly_fee"))
            .when(F.col("a.gl_account_id") == 4100, -(F.col("h.subtotal_amount") - F.col("p.monthly_fee")))
            .otherwise(-F.col("h.tax_amount"))
            .cast(DecimalType(14, 2)),
        )
        .select(
            (F.lit(yyyymm_prefix).cast(LongType()) + F.col("h.invoice_id") * F.lit(10) + F.col("a.line_no"))
            .cast(LongType())
            .alias("journal_line_id"),
            F.col("h.invoice_id").cast(LongType()).alias("invoice_id"),
            F.lit(None).cast(LongType()).alias("credit_note_id"),
            F.col("a.gl_account_id").cast(LongType()).alias("gl_account_id"),
            run_date_lit.alias("posting_dt"),
            _norm_ci(F.col("h.currency_cd")).alias("currency_cd"),
            F.when(F.col("signed_amount") >= 0, F.col("signed_amount"))
            .otherwise(F.lit(0))
            .cast(DecimalType(14, 2))
            .alias("debit_amount"),
            F.when(F.col("signed_amount") < 0, -F.col("signed_amount"))
            .otherwise(F.lit(0))
            .cast(DecimalType(14, 2))
            .alias("credit_amount"),
            F.lit("Monthly invoice posting").alias("description"),
        )
    )

    cr_line_specs = spark.createDataFrame(
        [(1, 1200), (2, 4100), (3, 2200)],
        ["line_no", "gl_account_id"],
    )
    cr_net = F.round(F.col("cr.amount") / (F.lit(1) + F.col("t.rate")), 2).cast(DecimalType(14, 2))
    cr_postings = (
        credit_notes.alias("cr")
        .join(inv_final.alias("h"), F.col("cr.invoice_id") == F.col("h.invoice_id"), "inner")
        .join(subs_n.alias("s"), F.col("h.subscription_id") == F.col("s.subscription_id"), "inner")
        .join(plans_n.alias("p"), F.col("s._plan_code_norm") == F.col("p._plan_code_norm"), "inner")
        .join(tax_rates.alias("t"), F.col("h.tax_rate_id") == F.col("t.tax_rate_id"), "inner")
        .filter((F.col("h.invoice_dt") <= run_date_lit) & (F.col("cr.credit_dt") <= run_date_lit))
        .crossJoin(cr_line_specs.alias("a"))
        .withColumn(
            "signed_amount",
            F.when(F.col("a.gl_account_id") == 1200, -F.col("cr.amount"))
            .when(F.col("a.gl_account_id") == 4100, cr_net)
            .otherwise(F.col("cr.amount") - cr_net)
            .cast(DecimalType(14, 2)),
        )
        .select(
            (
                F.lit(yyyymm_prefix + 500_000_000_000).cast(LongType())
                + F.col("cr.credit_note_id") * F.lit(10)
                + F.col("a.line_no")
            )
            .cast(LongType())
            .alias("journal_line_id"),
            F.col("h.invoice_id").cast(LongType()).alias("invoice_id"),
            F.col("cr.credit_note_id").cast(LongType()).alias("credit_note_id"),
            F.col("a.gl_account_id").cast(LongType()).alias("gl_account_id"),
            run_date_lit.alias("posting_dt"),
            _norm_ci(F.col("h.currency_cd")).alias("currency_cd"),
            F.when(F.col("signed_amount") >= 0, F.col("signed_amount"))
            .otherwise(F.lit(0))
            .cast(DecimalType(14, 2))
            .alias("debit_amount"),
            F.when(F.col("signed_amount") < 0, -F.col("signed_amount"))
            .otherwise(F.lit(0))
            .cast(DecimalType(14, 2))
            .alias("credit_amount"),
            F.lit("Credit note reversal").alias("description"),
        )
    )

    all_gl = existing_gl.unionByName(inv_postings).unionByName(cr_postings)
    assert_gl_balanced(all_gl)
    write_delta(all_gl, cfg, "silver", "GL_JOURNAL_LINE", mode="overwrite")

    return {
        "INVOICE_HDR": inv_final.count(),
        "INVOICE_LINE": inv_line_reloaded.count(),
        "GL_JOURNAL_LINE": read_delta(spark, cfg, "silver", "GL_JOURNAL_LINE").count(),
    }


def assert_gl_balanced(gl_df: DataFrame) -> None:
    """Fail if any currency has unbalanced total debits vs credits."""
    unbalanced = (
        gl_df.groupBy(_norm_ci(F.col("currency_cd")).alias("currency_cd"))
        .agg(
            F.sum("debit_amount").alias("total_debit"),
            F.sum("credit_amount").alias("total_credit"),
        )
        .filter(F.col("total_debit") != F.col("total_credit"))
        .collect()
    )
    if unbalanced:
        details = ", ".join(
            f"{r['currency_cd']}(debit={r['total_debit']}, credit={r['total_credit']})"
            for r in unbalanced
        )
        raise ValueError(f"GL journal out of balance by currency: {details}")
