"""Bronze layer: ingest headerless pipe-delimited billing landing feeds into Delta Lake."""

from __future__ import annotations

from pyspark.sql import SparkSession

from billing_lakehouse.config import LakehouseConfig
from billing_lakehouse.schemas import BILLING_SCHEMAS, DOCUMENTS_STORAGE_USAGE_SCHEMA
from billing_lakehouse.storage import ensure_schemas, write_delta


def _read_psv(spark: SparkSession, path: str, schema):
    return (
        spark.read.format("csv")
        .option("sep", "|")
        .option("header", "false")
        .option("nullValue", "")
        .option("emptyValue", None)
        .option("dateFormat", "yyyy-MM-dd")
        .schema(schema)
        .load(path)
    )


def run_bronze_ingest(spark: SparkSession, cfg: LakehouseConfig) -> dict[str, int]:
    """Read all 12 billing PSV feeds + upstream documents STORAGE_USAGE_DAILY feed into bronze Delta tables."""
    ensure_schemas(spark, cfg)
    counts: dict[str, int] = {}

    for table_name, schema in BILLING_SCHEMAS.items():
        df = _read_psv(spark, cfg.landing_file(table_name, area="billing"), schema)
        write_delta(df, cfg, "bronze", table_name, mode="overwrite")
        counts[table_name] = df.count()

    # Upstream documents.STORAGE_USAGE_DAILY feeds monthly storage charges into billing USAGE_DAILY & INVOICE_LINE.
    storage_df = _read_psv(
        spark,
        cfg.landing_file("STORAGE_USAGE_DAILY", area="documents"),
        DOCUMENTS_STORAGE_USAGE_SCHEMA,
    )
    write_delta(storage_df, cfg, "bronze", "STORAGE_USAGE_DAILY", mode="overwrite")
    counts["STORAGE_USAGE_DAILY"] = storage_df.count()

    return counts
