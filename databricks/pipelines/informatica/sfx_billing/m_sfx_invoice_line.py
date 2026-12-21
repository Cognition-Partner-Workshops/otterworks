"""PySpark + Delta Lake implementation of Informatica mapping m_SFX_INVOICE_LINE.

Folder:   SFX_BILLING
Workflow: wf_SFX_BILLING_DAILY
Session:  s_m_SFX_INVOICE_LINE (enabled, Treat source rows as=Update, Update else Insert=YES, Truncate=NO)
Source:   FF_INVOICE_LINE ($PMSourceFileDir/billing/INVOICE_LINE/$$LOAD_DATE.psv, pipe-delimited, no header)
Target:   SFX_BILLING.INVOICE_LINE (PK: INVOICE_LINE_ID)
"""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, IntegerType, LongType, StringType, StructField, StructType

from databricks.common.runtime import PipelineConfig, get_spark, merge_delta

MAPPING_NAME = "m_SFX_INVOICE_LINE"
FOLDER_NAME = "SFX_BILLING"
WORKFLOW_NAME = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_INVOICE_LINE"
SESSION_DISABLED = False
TARGET_SCHEMA = "sfx_billing"
TARGET_TABLE = "invoice_line"

FF_INVOICE_LINE_SCHEMA = StructType(
    [
        StructField("INVOICE_LINE_ID", StringType(), True),
        StructField("INVOICE_ID", StringType(), True),
        StructField("LINE_NO", StringType(), True),
        StructField("DESCRIPTION", StringType(), True),
        StructField("QUANTITY", StringType(), True),
        StructField("UNIT_PRICE", StringType(), True),
        StructField("LINE_AMOUNT", StringType(), True),
    ]
)


def _read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    load_date = config.param("$$LOAD_DATE") or config.load_date
    path = Path(config.landing_dir) / "billing" / "INVOICE_LINE" / f"{load_date}.psv"
    return (
        spark.read.option("header", False)
        .option("sep", "|")
        .option("quote", "")
        .option("nullValue", "")
        .option("emptyValue", "")
        .schema(FF_INVOICE_LINE_SCHEMA)
        .csv(str(path))
    )


def _to_bigint(col_name: str) -> F.Column:
    return F.trim(F.col(col_name)).cast(LongType())


def _to_integer(col_name: str) -> F.Column:
    return F.trim(F.col(col_name)).cast(IntegerType())


def _to_decimal(col_name: str, scale: int = 2) -> F.Column:
    return F.round(F.trim(F.col(col_name)).cast(DecimalType(38, 10)), scale).cast(
        DecimalType(14, scale)
    )


def transform(df: DataFrame) -> tuple[DataFrame, int]:
    """Apply SQ_FF_INVOICE_LINE -> EXP_INVOICE_LINE -> FIL_INVOICE_LINE transformations."""
    o_invoice_line_id = _to_bigint("INVOICE_LINE_ID")
    o_invoice_id = _to_bigint("INVOICE_ID")
    o_line_no = _to_integer("LINE_NO")
    o_description = F.ltrim(F.rtrim(F.col("DESCRIPTION")))
    o_quantity = _to_integer("QUANTITY")
    o_unit_price = _to_decimal("UNIT_PRICE", 2)
    o_line_amount = F.coalesce(
        _to_decimal("LINE_AMOUNT", 2),
        F.round(o_quantity.cast(DecimalType(14, 0)) * o_unit_price, 2).cast(DecimalType(14, 2)),
    )

    exp_df = df.select(
        o_invoice_line_id.alias("INVOICE_LINE_ID"),
        o_invoice_id.alias("INVOICE_ID"),
        o_line_no.alias("LINE_NO"),
        o_description.alias("DESCRIPTION"),
        o_quantity.alias("QUANTITY"),
        o_unit_price.alias("UNIT_PRICE"),
        o_line_amount.alias("LINE_AMOUNT"),
    )

    # FIL_INVOICE_LINE: NOT ISNULL(INVOICE_ID) AND NOT ISNULL(INVOICE_LINE_ID)
    valid_cond = F.col("INVOICE_ID").isNotNull() & F.col("INVOICE_LINE_ID").isNotNull()
    filtered_count = exp_df.filter(~valid_cond).count()
    valid_df = exp_df.filter(valid_cond)

    # PowerCenter row-by-row Update-else-Insert lets the last row for a PK win within a batch.
    dedup_window = Window.partitionBy("INVOICE_LINE_ID").orderBy(F.col("_row_order").desc())
    target_df = (
        valid_df.withColumn("_row_order", F.monotonically_increasing_id())
        .withColumn("_rn", F.row_number().over(dedup_window))
        .filter(F.col("_rn") == 1)
        .drop("_row_order", "_rn")
    )
    return target_df, filtered_count


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_INVOICE_LINE and upsert into Delta table sfx_billing.invoice_line."""
    src_df = _read_source(spark, config)
    target_df, filtered_rows = transform(src_df)
    rows_written = target_df.count()

    merge_delta(
        spark,
        target_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        key_cols=["INVOICE_LINE_ID"],
    )

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_written,
        "filtered_rows": filtered_rows,
        "rejected_rows": 0,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    session = get_spark(f"otterworks-{MAPPING_NAME}")
    try:
        metrics = run(session, cfg)
        print(json.dumps(metrics, indent=2))
    finally:
        session.stop()
