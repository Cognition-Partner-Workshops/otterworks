"""Parity verifier comparing Databricks Delta Lake billing marts against the live Teradata emulator oracle."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from decimal import Decimal
import json
import os
from pathlib import Path
import sys

import psycopg
from pyspark.sql import functions as F

from billing_lakehouse.config import LakehouseConfig
from billing_lakehouse.spark_session import get_spark
from billing_lakehouse.storage import read_delta


@dataclass
class ParityCheck:
    name: str
    passed: bool
    legacy_summary: str
    lakehouse_summary: str
    detail: str = ""


def _td_connect() -> psycopg.Connection:
    dsn = os.environ.get("TD_PG_DSN")
    if dsn:
        return psycopg.connect(dsn)
    return psycopg.connect(
        host=os.environ.get("TD_PG_HOST", "localhost"),
        port=int(os.environ.get("TD_PG_PORT", "5432")),
        dbname=os.environ.get("TD_PG_DB", "teradata"),
        user=os.environ.get("TD_PG_USER", "postgres"),
        password=os.environ.get("TD_PG_PASSWORD", ""),
    )


def _parse_psv(path: Path) -> list[list[str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing export file: {path}")
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line != ""]
    return [line.split("|") for line in lines]


def _dec(val) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"))


def _compare_currency_psv(name: str, legacy_path: Path, lakehouse_path: Path) -> ParityCheck:
    def load(p: Path) -> dict[str, tuple[int, Decimal]]:
        out: dict[str, tuple[int, Decimal]] = {}
        for row in _parse_psv(p):
            ccy = row[0].strip().upper()
            out[ccy] = (int(row[1]), _dec(row[2]))
        return out

    leg = load(legacy_path)
    lh = load(lakehouse_path)
    passed = leg == lh
    leg_total = sum((v[1] for v in leg.values()), Decimal("0.00"))
    lh_total = sum((v[1] for v in lh.values()), Decimal("0.00"))
    detail = "" if passed else f"diff: legacy={leg} vs lakehouse={lh}"
    return ParityCheck(
        name=name,
        passed=passed,
        legacy_summary=f"{len(leg)} currencies, sum={leg_total:.2f}",
        lakehouse_summary=f"{len(lh)} currencies, sum={lh_total:.2f}",
        detail=detail,
    )


def run_parity_checks(
    cfg: LakehouseConfig,
    legacy_exports_dir: Path,
    spark=None,
) -> list[ParityCheck]:
    owns_spark = spark is None
    if owns_spark:
        spark = get_spark(app_name="billing-parity-verify", warehouse_dir=cfg.lakehouse_dir / "_spark_warehouse")

    checks: list[ParityCheck] = []
    conn = _td_connect()
    try:
        with conn.cursor() as cur:
            # 1. Core table row counts (13 tables)
            core_table_queries = (
                ("CUSTOMER_ACCOUNT", "SELECT COUNT(*) FROM sfx_billing.customer_account"),
                ("CUSTOMER_ACCOUNT_HIST", "SELECT COUNT(*) FROM sfx_billing.customer_account_hist"),
                ("PLAN_CATALOG", "SELECT COUNT(*) FROM sfx_billing.plan_catalog"),
                ("SUBSCRIPTION", "SELECT COUNT(*) FROM sfx_billing.subscription"),
                ("INVOICE_HDR", "SELECT COUNT(*) FROM sfx_billing.invoice_hdr"),
                ("INVOICE_LINE", "SELECT COUNT(*) FROM sfx_billing.invoice_line"),
                ("PAYMENT", "SELECT COUNT(*) FROM sfx_billing.payment"),
                ("CREDIT_NOTE", "SELECT COUNT(*) FROM sfx_billing.credit_note"),
                ("TAX_RATE", "SELECT COUNT(*) FROM sfx_billing.tax_rate"),
                ("USAGE_DAILY", "SELECT COUNT(*) FROM sfx_billing.usage_daily"),
                ("BILLING_ADJ", "SELECT COUNT(*) FROM sfx_billing.billing_adj"),
                ("GL_ACCOUNT", "SELECT COUNT(*) FROM sfx_billing.gl_account"),
                ("GL_JOURNAL_LINE", "SELECT COUNT(*) FROM sfx_billing.gl_journal_line"),
            )
            mismatches = []
            for tbl, count_sql in core_table_queries:
                cur.execute(count_sql)
                td_cnt = cur.fetchone()[0]
                lh_cnt = read_delta(spark, cfg, "silver", tbl).count()
                if td_cnt != lh_cnt:
                    mismatches.append(f"{tbl}: td={td_cnt} vs lh={lh_cnt}")
            checks.append(ParityCheck(
                name="core_table_row_counts",
                passed=not mismatches,
                legacy_summary=f"{len(core_table_queries)} tables",
                lakehouse_summary=f"{len(core_table_queries) - len(mismatches)}/{len(core_table_queries)} matched",
                detail="; ".join(mismatches),
            ))

            # 2. INVOICE_HDR row-by-row numeric & period-close parity
            cur.execute("""
                SELECT invoice_id, subtotal_amount, tax_amount, total_amount,
                       currency_control_total, COALESCE(TRIM(period_closed_cd), ''),
                       period_key, TRIM(invoice_period), invoice_month, prior_period_end_dt
                FROM sfx_billing.invoice_hdr ORDER BY invoice_id
            """)
            td_inv = {
                r[0]: (_dec(r[1]), _dec(r[2]), _dec(r[3]), _dec(r[4]), r[5], r[6], r[7], r[8], str(r[9]))
                for r in cur.fetchall()
            }
            lh_inv_rows = (
                read_delta(spark, cfg, "silver", "INVOICE_HDR")
                .select(
                    "invoice_id",
                    "subtotal_amount",
                    "tax_amount",
                    "total_amount",
                    "currency_control_total",
                    F.coalesce(F.trim(F.col("period_closed_cd")), F.lit("")).alias("period_closed_cd"),
                    "period_key",
                    F.trim(F.col("invoice_period")).alias("invoice_period"),
                    "invoice_month",
                    "prior_period_end_dt",
                )
                .orderBy("invoice_id")
                .collect()
            )
            lh_inv = {
                r["invoice_id"]: (
                    _dec(r["subtotal_amount"]),
                    _dec(r["tax_amount"]),
                    _dec(r["total_amount"]),
                    _dec(r["currency_control_total"]),
                    r["period_closed_cd"],
                    r["period_key"],
                    r["invoice_period"],
                    r["invoice_month"],
                    str(r["prior_period_end_dt"]),
                )
                for r in lh_inv_rows
            }
            inv_diffs = [k for k in set(td_inv) | set(lh_inv) if td_inv.get(k) != lh_inv.get(k)]
            checks.append(ParityCheck(
                name="silver_invoice_hdr_row_parity",
                passed=not inv_diffs,
                legacy_summary=f"{len(td_inv)} rows, sum(total)={sum((v[2] for v in td_inv.values()), Decimal('0.00')):.2f}",
                lakehouse_summary=f"{len(lh_inv)} rows, sum(total)={sum((v[2] for v in lh_inv.values()), Decimal('0.00')):.2f}",
                detail="" if not inv_diffs else f"{len(inv_diffs)} mismatched invoice_ids (first: {inv_diffs[:3]})",
            ))

            # 3. INVOICE_LINE count and sum(line_amount)
            cur.execute("SELECT COUNT(*), SUM(line_amount) FROM sfx_billing.invoice_line")
            td_il_cnt, td_il_sum = cur.fetchone()
            lh_il = read_delta(spark, cfg, "silver", "INVOICE_LINE").agg(
                F.count("*").alias("cnt"), F.sum("line_amount").alias("amt")
            ).collect()[0]
            checks.append(ParityCheck(
                name="silver_invoice_line_totals",
                passed=(td_il_cnt == lh_il["cnt"] and _dec(td_il_sum) == _dec(lh_il["amt"])),
                legacy_summary=f"{td_il_cnt} rows, sum={_dec(td_il_sum):.2f}",
                lakehouse_summary=f"{lh_il['cnt']} rows, sum={_dec(lh_il['amt']):.2f}",
            ))

            # 4. GL_JOURNAL_LINE per-currency debit/credit parity + balance check
            cur.execute("""
                SELECT UPPER(TRIM(currency_cd)), COUNT(*), SUM(debit_amount), SUM(credit_amount)
                FROM sfx_billing.gl_journal_line
                GROUP BY UPPER(TRIM(currency_cd)) ORDER BY 1
            """)
            td_gl = {r[0]: (r[1], _dec(r[2]), _dec(r[3])) for r in cur.fetchall()}
            lh_gl_rows = (
                read_delta(spark, cfg, "silver", "GL_JOURNAL_LINE")
                .groupBy(F.upper(F.trim(F.col("currency_cd"))).alias("ccy"))
                .agg(
                    F.count("*").alias("cnt"),
                    F.sum("debit_amount").alias("dr"),
                    F.sum("credit_amount").alias("cr"),
                )
                .collect()
            )
            lh_gl = {r["ccy"]: (r["cnt"], _dec(r["dr"]), _dec(r["cr"])) for r in lh_gl_rows}
            balanced = all(v[1] == v[2] for v in lh_gl.values())
            checks.append(ParityCheck(
                name="silver_gl_journal_by_currency",
                passed=(td_gl == lh_gl and balanced),
                legacy_summary=f"{sum(v[0] for v in td_gl.values())} lines, dr={sum((v[1] for v in td_gl.values()), Decimal('0.00')):.2f}",
                lakehouse_summary=f"{sum(v[0] for v in lh_gl.values())} lines, dr={sum((v[1] for v in lh_gl.values()), Decimal('0.00')):.2f}, balanced={balanced}",
                detail="" if td_gl == lh_gl else f"td={td_gl} vs lh={lh_gl}",
            ))

            # 5. Gold mart_invoice_revenue vs live Teradata V_INVOICE_REVENUE
            cur.execute("""
                SELECT UPPER(TRIM(currency_cd)), TRIM(invoice_period),
                       SUM(invoice_count)::BIGINT, SUM(total_amount)
                FROM sfx_billing.v_invoice_revenue
                GROUP BY UPPER(TRIM(currency_cd)), TRIM(invoice_period)
                ORDER BY 1, 2
            """)
            td_rev = {(r[0], r[1]): (int(r[2]), _dec(r[3])) for r in cur.fetchall()}
            lh_rev_rows = read_delta(spark, cfg, "gold", "mart_invoice_revenue").collect()
            lh_rev = {
                (r["currency_cd"].strip().upper(), r["invoice_period"].strip()): (
                    int(r["invoice_count"]),
                    _dec(r["total_amount"]),
                )
                for r in lh_rev_rows
            }
            checks.append(ParityCheck(
                name="gold_mart_invoice_revenue_vs_view",
                passed=td_rev == lh_rev,
                legacy_summary=f"{len(td_rev)} buckets, sum={sum((v[1] for v in td_rev.values()), Decimal('0.00')):.2f}",
                lakehouse_summary=f"{len(lh_rev)} buckets, sum={sum((v[1] for v in lh_rev.values()), Decimal('0.00')):.2f}",
                detail="" if td_rev == lh_rev else f"td={td_rev} vs lh={lh_rev}",
            ))

            # 6. Gold mart_partner_invoice_balance vs live Teradata payment aggregation
            cur.execute("""
                SELECT h.invoice_id, h.total_amount - COALESCE(p.paid, 0) AS open_balance
                FROM sfx_billing.invoice_hdr h
                LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM sfx_billing.payment GROUP BY invoice_id) p
                  ON p.invoice_id = h.invoice_id
                ORDER BY h.invoice_id
            """)
            td_open = {r[0]: _dec(r[1]) for r in cur.fetchall()}
            lh_open_rows = read_delta(spark, cfg, "gold", "mart_partner_invoice_balance").select(
                "invoice_id", "open_balance"
            ).collect()
            lh_open = {r["invoice_id"]: _dec(r["open_balance"]) for r in lh_open_rows}
            checks.append(ParityCheck(
                name="gold_mart_partner_invoice_balance",
                passed=td_open == lh_open,
                legacy_summary=f"{len(td_open)} invoices, sum(open)={sum(td_open.values(), Decimal('0.00')):.2f}",
                lakehouse_summary=f"{len(lh_open)} invoices, sum(open)={sum(lh_open.values(), Decimal('0.00')):.2f}",
            ))

        # 7-13. PSV Export Parity Checks against Legacy Nightly Run
        checks.append(_compare_currency_psv(
            "export_currency_daily_psv",
            legacy_exports_dir / "currency_daily.psv",
            cfg.export_dir / "currency_daily.psv",
        ))
        checks.append(_compare_currency_psv(
            "export_invoice_monthly_psv",
            legacy_exports_dir / "invoice_monthly.psv",
            cfg.export_dir / "invoice_monthly.psv",
        ))
        checks.append(_compare_currency_psv(
            "export_period_close_psv",
            legacy_exports_dir / "period_close.psv",
            cfg.export_dir / "period_close.psv",
        ))

        # GL trial balance PSV
        def load_tb(p: Path) -> dict[str, tuple[str, Decimal, Decimal]]:
            return {r[0].strip(): (r[1].strip(), _dec(r[2]), _dec(r[3])) for r in _parse_psv(p)}

        td_tb = load_tb(legacy_exports_dir / "gl_trial_balance.psv")
        lh_tb = load_tb(cfg.export_dir / "gl_trial_balance.psv")
        checks.append(ParityCheck(
            name="export_gl_trial_balance_psv",
            passed=td_tb == lh_tb,
            legacy_summary=f"{len(td_tb)} rows, TOTAL dr={td_tb['TOTAL'][1]:.2f} cr={td_tb['TOTAL'][2]:.2f}",
            lakehouse_summary=f"{len(lh_tb)} rows, TOTAL dr={lh_tb['TOTAL'][1]:.2f} cr={lh_tb['TOTAL'][2]:.2f}",
            detail="" if td_tb == lh_tb else f"td={td_tb} vs lh={lh_tb}",
        ))

        # Account status SCD2 extract PSV
        acct_file = f"account_status_{cfg.business_date}.psv"
        td_as = sorted(tuple(c.strip().upper() for c in r) for r in _parse_psv(legacy_exports_dir / acct_file))
        lh_as = sorted(tuple(c.strip().upper() for c in r) for r in _parse_psv(cfg.export_dir / acct_file))
        checks.append(ParityCheck(
            name=f"export_{acct_file}",
            passed=td_as == lh_as,
            legacy_summary=f"{len(td_as)} groups, total accounts={sum(int(r[3]) for r in td_as)}",
            lakehouse_summary=f"{len(lh_as)} groups, total accounts={sum(int(r[3]) for r in lh_as)}",
            detail="" if td_as == lh_as else f"td={td_as} vs lh={lh_as}",
        ))

        # Subscription plans PSV
        def load_sp(p: Path) -> dict[int, tuple[int, str, Decimal]]:
            return {int(r[0]): (int(r[1]), r[2].strip().upper(), _dec(r[3])) for r in _parse_psv(p)}

        td_sp = load_sp(legacy_exports_dir / "subscription_plans.psv")
        lh_sp = load_sp(cfg.export_dir / "subscription_plans.psv")
        checks.append(ParityCheck(
            name="export_subscription_plans_psv",
            passed=td_sp == lh_sp,
            legacy_summary=f"{len(td_sp)} subscriptions, sum(fee)={sum((v[2] for v in td_sp.values()), Decimal('0.00')):.2f}",
            lakehouse_summary=f"{len(lh_sp)} subscriptions, sum(fee)={sum((v[2] for v in lh_sp.values()), Decimal('0.00')):.2f}",
        ))

        # Invoice periods PSV
        td_ip = [tuple(c.strip() for c in r) for r in _parse_psv(legacy_exports_dir / "invoice_periods.psv")]
        lh_ip = [tuple(c.strip() for c in r) for r in _parse_psv(cfg.export_dir / "invoice_periods.psv")]
        checks.append(ParityCheck(
            name="export_invoice_periods_psv",
            passed=td_ip == lh_ip,
            legacy_summary=f"{len(td_ip)} rows",
            lakehouse_summary=f"{len(lh_ip)} rows",
        ))
    finally:
        conn.close()
        if owns_spark:
            spark.stop()

    return checks


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[3]  # warehouse/
    parser = argparse.ArgumentParser(description="Verify parity between Teradata oracle and Databricks Delta Lake marts.")
    parser.add_argument("--business-date", default="20261109")
    parser.add_argument("--landing-dir", type=Path, default=root / "landing")
    parser.add_argument("--lakehouse-dir", type=Path, default=root / "databricks" / ".local-lakehouse")
    parser.add_argument("--export-dir", type=Path, default=root / "databricks" / "exports")
    parser.add_argument("--legacy-exports-dir", type=Path, default=root / "exports")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    cfg = LakehouseConfig(
        business_date=args.business_date,
        landing_dir=args.landing_dir,
        lakehouse_dir=args.lakehouse_dir,
        export_dir=args.export_dir,
    )
    checks = run_parity_checks(cfg, args.legacy_exports_dir)

    print("\nCHECK | STATUS | LEGACY ORACLE | DATABRICKS LAKEHOUSE")
    print("-" * 100)
    for chk in checks:
        status = "PASS" if chk.passed else "FAIL"
        print(f"{chk.name} | {status} | {chk.legacy_summary} | {chk.lakehouse_summary}")
        if chk.detail:
            print(f"  DETAIL: {chk.detail}")

    passed_cnt = sum(1 for c in checks if c.passed)
    print(f"\nPARITY SUMMARY: {passed_cnt}/{len(checks)} checks passed.")

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps([asdict(c) for c in checks], indent=2),
            encoding="utf-8",
        )

    return 0 if passed_cnt == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
