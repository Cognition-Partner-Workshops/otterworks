"""CLI and Databricks Workflow task entry point for the OtterWorks billing lakehouse pipeline."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from billing_lakehouse.bronze import run_bronze_ingest
from billing_lakehouse.config import LakehouseConfig
from billing_lakehouse.gold import run_gold_marts
from billing_lakehouse.silver import (
    run_silver_account_history,
    run_silver_core_load,
    run_silver_monthly_invoice_and_close,
)
from billing_lakehouse.spark_session import get_spark

STAGES = (
    "bronze_ingest",
    "silver_account_history",
    "silver_core_load",
    "silver_monthly_invoice",
    "gold_marts",
)


def run_stage(spark, cfg: LakehouseConfig, stage: str) -> dict:
    if stage == "bronze_ingest":
        return run_bronze_ingest(spark, cfg)
    if stage == "silver_account_history":
        return {"customer_account_hist": run_silver_account_history(spark, cfg)}
    if stage == "silver_core_load":
        return run_silver_core_load(spark, cfg)
    if stage == "silver_monthly_invoice":
        return run_silver_monthly_invoice_and_close(spark, cfg)
    if stage == "gold_marts":
        return run_gold_marts(spark, cfg)
    raise ValueError(f"Unknown stage: {stage}")


def run_pipeline(cfg: LakehouseConfig, stage: str = "all", spark=None) -> list[tuple[str, float, dict]]:
    owns_spark = spark is None
    if owns_spark:
        spark = get_spark(warehouse_dir=cfg.lakehouse_dir / "_spark_warehouse")
    stages_to_run = STAGES if stage == "all" else (stage,)
    results: list[tuple[str, float, dict]] = []
    try:
        for name in stages_to_run:
            t0 = time.perf_counter()
            summary = run_stage(spark, cfg, name)
            elapsed = time.perf_counter() - t0
            results.append((name, elapsed, summary))
            print(f"[billing_lakehouse] {name} completed in {elapsed:.2f}s -> {summary}", flush=True)
    finally:
        if owns_spark:
            spark.stop()
    return results


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = Path(__file__).resolve().parents[3]  # warehouse/
    parser = argparse.ArgumentParser(description="Run OtterWorks Databricks billing lakehouse pipeline.")
    parser.add_argument("--stage", choices=("all",) + STAGES, default="all")
    parser.add_argument("--business-date", default="20261109")
    parser.add_argument("--landing-dir", type=Path, default=root / "landing")
    parser.add_argument("--lakehouse-dir", type=Path, default=root / "databricks" / ".local-lakehouse")
    parser.add_argument("--export-dir", type=Path, default=root / "databricks" / "exports")
    parser.add_argument("--catalog", default="")
    parser.add_argument("--bronze-schema", default="bronze_billing")
    parser.add_argument("--silver-schema", default="silver_billing")
    parser.add_argument("--gold-schema", default="gold_billing")
    parser.add_argument("--use-unity-catalog", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = LakehouseConfig(
        business_date=args.business_date,
        landing_dir=args.landing_dir,
        lakehouse_dir=args.lakehouse_dir,
        export_dir=args.export_dir,
        catalog=args.catalog,
        bronze_schema=args.bronze_schema,
        silver_schema=args.silver_schema,
        gold_schema=args.gold_schema,
        use_unity_catalog=args.use_unity_catalog,
    )
    run_pipeline(cfg, stage=args.stage)
    return 0


if __name__ == "__main__":
    sys.exit(main())
