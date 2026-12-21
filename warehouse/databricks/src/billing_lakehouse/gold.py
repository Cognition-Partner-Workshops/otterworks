"""Gold layer: billing warehouse marts, semantic views, and legacy-compatible PSV extracts."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType

from billing_lakehouse.config import LakehouseConfig
from billing_lakehouse.storage import ensure_schemas, read_delta, write_delta


def _norm_ci(col_expr):
    return F.upper(F.trim(col_expr))


def _fmt_val(val) -> str:
    if val is None:
        return ""
    if isinstance(val, Decimal):
        return f"{val:.2f}"
    return str(val)


def _write_psv(rows: list, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["|".join(_fmt_val(v) for v in row) for row in rows]
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def run_gold_marts(spark: SparkSession, cfg: LakehouseConfig) -> dict[str, int]:
    """Build all gold billing Delta marts and write legacy-compatible PSV extracts."""
    ensure_schemas(spark, cfg)
    run_date_lit = F.lit(cfg.run_date).cast("date")
    prev_start_lit = F.lit(cfg.prev_month_start).cast("date")
    prev_end_lit = F.lit(cfg.prev_month_end).cast("date")

    accounts = read_delta(spark, cfg, "silver", "CUSTOMER_ACCOUNT")
    account_hist = read_delta(spark, cfg, "silver", "customer_account_hist")
    plans = read_delta(spark, cfg, "silver", "PLAN_CATALOG")
    subs = read_delta(spark, cfg, "silver", "SUBSCRIPTION")
    inv_pre = read_delta(spark, cfg, "silver", "invoice_hdr_pre_monthly")
    inv_hdr = read_delta(spark, cfg, "silver", "INVOICE_HDR")
    payments = read_delta(spark, cfg, "silver", "PAYMENT")
    gl_acct = read_delta(spark, cfg, "silver", "GL_ACCOUNT")
    gl_lines = read_delta(spark, cfg, "silver", "GL_JOURNAL_LINE")

    counts: dict[str, int] = {}

    # 1. mart_account_invoices (replaces SFX_BILLING.V_ACCOUNT_INVOICES)
    mart_account_invoices = (
        accounts.alias("a")
        .join(inv_hdr.alias("i"), F.col("a.customer_id") == F.col("i.customer_id"), "inner")
        .select(
            F.col("a.customer_id"),
            F.col("a.account_name"),
            F.col("i.invoice_id"),
            F.col("i.invoice_dt"),
            _norm_ci(F.col("i.currency_cd")).alias("currency_cd"),
            F.col("i.total_amount"),
        )
    )
    write_delta(mart_account_invoices, cfg, "gold", "mart_account_invoices")
    counts["mart_account_invoices"] = mart_account_invoices.count()

    # 2. mart_subscription_plans (replaces V_SUBSCRIPTION_PLANS & M_SUBSCRIPTION_PLANS -> subscription_plans.psv)
    mart_subscription_plans = (
        subs.alias("s")
        .join(plans.alias("p"), _norm_ci(F.col("s.plan_code")) == _norm_ci(F.col("p.plan_code")), "inner")
        .select(
            F.col("s.subscription_id"),
            F.col("s.customer_id"),
            _norm_ci(F.col("p.plan_code")).alias("plan_code"),
            F.col("p.monthly_fee").cast(DecimalType(14, 2)).alias("monthly_fee"),
        )
        .orderBy("subscription_id")
    )
    write_delta(mart_subscription_plans, cfg, "gold", "mart_subscription_plans")
    counts["mart_subscription_plans"] = mart_subscription_plans.count()
    _write_psv(mart_subscription_plans.collect(), cfg.export_dir / "subscription_plans.psv")

    # 3. mart_invoice_base (replaces SFX_BILLING.V_INVOICE_BASE)
    mart_invoice_base = mart_account_invoices.select(
        "customer_id", "account_name", "invoice_id", "invoice_dt", "currency_cd", "total_amount"
    )
    write_delta(mart_invoice_base, cfg, "gold", "mart_invoice_base")
    counts["mart_invoice_base"] = mart_invoice_base.count()

    # 4. mart_invoice_revenue (replaces SFX_BILLING.V_INVOICE_REVENUE)
    mart_invoice_revenue = (
        mart_invoice_base.groupBy(
            F.col("currency_cd"),
            F.date_format(F.col("invoice_dt"), "yyyy-MM").alias("invoice_period"),
        )
        .agg(
            F.count("*").alias("invoice_count"),
            F.sum("total_amount").cast(DecimalType(14, 2)).alias("total_amount"),
        )
        .orderBy("currency_cd", "invoice_period")
    )
    write_delta(mart_invoice_revenue, cfg, "gold", "mart_invoice_revenue")
    counts["mart_invoice_revenue"] = mart_invoice_revenue.count()

    # 5. mart_currency_daily (replaces 11_currency_daily.bteq -> currency_daily.psv)
    mart_currency_daily = (
        inv_pre.groupBy(_norm_ci(F.col("currency_cd")).alias("currency_cd"))
        .agg(
            F.count("*").alias("invoice_count"),
            F.sum("total_amount").cast(DecimalType(14, 2)).alias("total_amount"),
        )
        .orderBy("currency_cd")
    )
    write_delta(mart_currency_daily, cfg, "gold", "mart_currency_daily")
    counts["mart_currency_daily"] = mart_currency_daily.count()
    _write_psv(mart_currency_daily.collect(), cfg.export_dir / "currency_daily.psv")

    # 6. mart_invoice_monthly (replaces 12_invoice_monthly.bteq -> invoice_monthly.psv)
    mart_invoice_monthly = (
        inv_hdr.groupBy(_norm_ci(F.col("currency_cd")).alias("currency_cd"))
        .agg(
            F.count("*").alias("invoice_count"),
            F.sum("total_amount").cast(DecimalType(14, 2)).alias("total_amount"),
        )
        .orderBy("currency_cd")
    )
    write_delta(mart_invoice_monthly, cfg, "gold", "mart_invoice_monthly")
    counts["mart_invoice_monthly"] = mart_invoice_monthly.count()
    _write_psv(mart_invoice_monthly.collect(), cfg.export_dir / "invoice_monthly.psv")

    # 7. mart_gl_trial_balance (replaces 12_invoice_monthly.bteq -> gl_trial_balance.psv)
    gl_by_acct = (
        gl_acct.alias("a")
        .join(gl_lines.alias("j"), F.col("a.gl_account_id") == F.col("j.gl_account_id"), "left")
        .groupBy(F.trim(F.col("a.account_number")).alias("account_number"), F.col("a.account_name"))
        .agg(
            F.coalesce(F.sum("j.debit_amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("debit_amount"),
            F.coalesce(F.sum("j.credit_amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("credit_amount"),
        )
    )
    gl_total = gl_lines.agg(
        F.lit("TOTAL").alias("account_number"),
        F.lit("All accounts").alias("account_name"),
        F.coalesce(F.sum("debit_amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("debit_amount"),
        F.coalesce(F.sum("credit_amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("credit_amount"),
    )
    mart_gl_trial_balance = gl_by_acct.unionByName(gl_total).orderBy("account_number")
    write_delta(mart_gl_trial_balance, cfg, "gold", "mart_gl_trial_balance")
    counts["mart_gl_trial_balance"] = mart_gl_trial_balance.count()
    _write_psv(mart_gl_trial_balance.collect(), cfg.export_dir / "gl_trial_balance.psv")

    # 8. mart_invoice_periods (replaces 13_period_close.bteq -> invoice_periods.psv)
    mart_invoice_periods = (
        inv_hdr.select(
            F.col("invoice_id"),
            F.col("prior_period_end_dt").alias("prior_dt"),
            F.col("invoice_month").alias("month_no"),
            F.col("period_key"),
            F.col("invoice_period"),
            run_date_lit.alias("run_dt"),
        )
        .orderBy("invoice_id")
    )
    write_delta(mart_invoice_periods, cfg, "gold", "mart_invoice_periods")
    counts["mart_invoice_periods"] = mart_invoice_periods.count()
    _write_psv(mart_invoice_periods.collect(), cfg.export_dir / "invoice_periods.psv")

    # 9. mart_period_close (replaces 13_period_close.bteq -> period_close.psv)
    mart_period_close = (
        inv_hdr.filter((F.col("bill_dt") >= prev_start_lit) & (F.col("bill_dt") <= prev_end_lit))
        .groupBy(_norm_ci(F.col("currency_cd")).alias("currency_cd"))
        .agg(
            F.count("*").alias("invoice_count"),
            F.sum("total_amount").cast(DecimalType(14, 2)).alias("total_amount"),
        )
        .orderBy("currency_cd")
    )
    write_delta(mart_period_close, cfg, "gold", "mart_period_close")
    counts["mart_period_close"] = mart_period_close.count()
    _write_psv(mart_period_close.collect(), cfg.export_dir / "period_close.psv")

    # 10. mart_account_status_daily (replaces 14_account_history_extract.bteq -> account_status_YYYYMMDD.psv)
    mart_account_status_daily = (
        account_hist.filter(
            (F.col("valid_from_dt") <= run_date_lit) & (F.col("valid_to_dt") > run_date_lit)
        )
        .groupBy(
            run_date_lit.alias("business_dt"),
            F.col("status_cd"),
            F.col("currency_cd"),
        )
        .agg(F.count("*").alias("account_count"))
        .orderBy(F.col("status_cd").asc_nulls_last(), F.col("currency_cd").asc_nulls_last())
    )
    write_delta(mart_account_status_daily, cfg, "gold", "mart_account_status_daily")
    counts["mart_account_status_daily"] = mart_account_status_daily.count()
    _write_psv(
        mart_account_status_daily.collect(),
        cfg.export_dir / f"account_status_{cfg.business_date}.psv",
    )

    # 11. mart_partner_invoice_balance (shared balance mart for partner-extract & AR aging consumers)
    paid_by_inv = payments.groupBy("invoice_id").agg(
        F.coalesce(F.sum("amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("paid_amount")
    )
    mart_partner_invoice_balance = (
        inv_hdr.alias("h")
        .join(accounts.alias("a"), F.col("h.customer_id") == F.col("a.customer_id"), "inner")
        .join(paid_by_inv.alias("p"), F.col("h.invoice_id") == F.col("p.invoice_id"), "left")
        .select(
            F.col("h.invoice_id"),
            F.trim(F.col("h.invoice_number")).alias("invoice_number"),
            F.col("a.customer_id"),
            F.trim(F.col("a.account_number")).alias("account_number"),
            F.col("h.invoice_dt"),
            F.col("h.bill_dt"),
            _norm_ci(F.col("h.currency_cd")).alias("currency_cd"),
            F.col("h.total_amount").cast(DecimalType(14, 2)).alias("total_amount"),
            F.coalesce(F.col("h.tax_amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("tax_amount"),
            F.coalesce(F.col("p.paid_amount"), F.lit(0)).cast(DecimalType(14, 2)).alias("paid_amount"),
            (F.col("h.total_amount") - F.coalesce(F.col("p.paid_amount"), F.lit(0)))
            .cast(DecimalType(14, 2))
            .alias("open_balance"),
        )
        .orderBy("invoice_number")
    )
    write_delta(mart_partner_invoice_balance, cfg, "gold", "mart_partner_invoice_balance")
    counts["mart_partner_invoice_balance"] = mart_partner_invoice_balance.count()

    return counts
