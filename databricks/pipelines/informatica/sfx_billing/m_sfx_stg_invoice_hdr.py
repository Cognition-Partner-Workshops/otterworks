"""PySpark + Delta Lake conversion of Informatica PowerCenter mapping m_SFX_STG_INVOICE_HDR.

Folder:   SFX_BILLING
Workflow: wf_SFX_BILLING_DAILY (worklet wklt_SFX_BILLING_STAGE -> session s_m_SFX_STG_INVOICE_HDR)
Source:   Flat File FF_INVOICE_HDR ($PMSourceFileDir/billing/INVOICE_HDR/$$LOAD_DATE.psv)
Target:   SFX_BILLING.STG_INVOICE_HDR (Truncate target table = YES, Treat source rows as = Insert)
"""

from __future__ import annotations

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import (
    DateType,
    DecimalType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from databricks.common.runtime import PipelineConfig, get_spark, write_delta

MAPPING_NAME = "m_SFX_STG_INVOICE_HDR"
FOLDER_NAME = "SFX_BILLING"
WORKFLOW_NAME = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_STG_INVOICE_HDR"
SESSION_DISABLED = False
TARGET_SCHEMA = "SFX_BILLING"
TARGET_TABLE = "STG_INVOICE_HDR"
DEFAULT_CURRENCY = "USD"

SOURCE_SCHEMA = StructType([
    StructField("INVOICE_ID", StringType(), True),
    StructField("CUSTOMER_ID", StringType(), True),
    StructField("SUBSCRIPTION_ID", StringType(), True),
    StructField("INVOICE_DT", StringType(), True),
    StructField("BILL_DT", StringType(), True),
    StructField("PERIOD_START_DT", StringType(), True),
    StructField("CURRENCY_CD", StringType(), True),
    StructField("TOTAL_AMOUNT", StringType(), True),
    StructField("INVOICE_NUMBER", StringType(), True),
    StructField("TAX_RATE_ID", StringType(), True),
    StructField("SUBTOTAL_AMOUNT", StringType(), True),
    StructField("TAX_AMOUNT", StringType(), True),
    StructField("INVOICE_PERIOD", StringType(), True),
    StructField("PERIOD_KEY", StringType(), True),
    StructField("PRIOR_PERIOD_END_DT", StringType(), True),
    StructField("INVOICE_MONTH", StringType(), True),
    StructField("PERIOD_CLOSED_CD", StringType(), True),
    StructField("CURRENCY_CONTROL_TOTAL", StringType(), True),
])


def _read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Read headerless pipe-delimited FF_INVOICE_HDR flat file (SKIPROWS=0, QUOTE_CHARACTER=NONE)."""
    load_date = config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date
    file_path = Path(config.landing_dir) / "billing" / "INVOICE_HDR" / f"{load_date}.psv"
    if not file_path.exists():
        raise FileNotFoundError(f"FF_INVOICE_HDR source file not found: {file_path}")
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "")
        .option("nullValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(file_path))
    )


def _to_bigint(col_name: str):
    return F.trim(F.col(col_name)).cast(DecimalType(38, 10)).cast(LongType())


def _to_integer(col_name: str):
    return F.trim(F.col(col_name)).cast(DecimalType(38, 10)).cast(IntegerType())


def _to_decimal(col_name: str, precision: int = 14, scale: int = 2):
    return F.round(F.trim(F.col(col_name)).cast(DecimalType(28, 10)), scale).cast(
        DecimalType(precision, scale)
    )


def _to_date(col_name: str):
    return F.to_date(F.trim(F.col(col_name)), "yyyy-MM-dd").cast(DateType())


def transform(df: DataFrame, currency_default: str = DEFAULT_CURRENCY) -> DataFrame:
    """Apply SQ_FF_INVOICE_HDR and EXP_INVOICE_HDR transformations."""
    return df.select(
        _to_bigint("INVOICE_ID").alias("INVOICE_ID"),
        _to_bigint("CUSTOMER_ID").alias("CUSTOMER_ID"),
        _to_bigint("SUBSCRIPTION_ID").alias("SUBSCRIPTION_ID"),
        _to_date("INVOICE_DT").alias("INVOICE_DT"),
        _to_date("BILL_DT").alias("BILL_DT"),
        _to_date("PERIOD_START_DT").alias("PERIOD_START_DT"),
        F.coalesce(F.upper(F.trim(F.col("CURRENCY_CD"))), F.lit(currency_default)).alias("CURRENCY_CD"),
        _to_decimal("TOTAL_AMOUNT", 14, 2).alias("TOTAL_AMOUNT"),
        F.upper(F.trim(F.col("INVOICE_NUMBER"))).alias("INVOICE_NUMBER"),
        _to_bigint("TAX_RATE_ID").alias("TAX_RATE_ID"),
        _to_decimal("SUBTOTAL_AMOUNT", 14, 2).alias("SUBTOTAL_AMOUNT"),
        _to_decimal("TAX_AMOUNT", 14, 2).alias("TAX_AMOUNT"),
        F.trim(F.col("INVOICE_PERIOD")).alias("INVOICE_PERIOD"),
        _to_integer("PERIOD_KEY").alias("PERIOD_KEY"),
        _to_date("PRIOR_PERIOD_END_DT").alias("PRIOR_PERIOD_END_DT"),
        _to_integer("INVOICE_MONTH").alias("INVOICE_MONTH"),
        F.trim(F.col("PERIOD_CLOSED_CD")).alias("PERIOD_CLOSED_CD"),
        _to_decimal("CURRENCY_CONTROL_TOTAL", 14, 2).alias("CURRENCY_CONTROL_TOTAL"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_STG_INVOICE_HDR and write SFX_BILLING.STG_INVOICE_HDR as a Delta table."""
    currency_default = (
        config.param("$$CURRENCY_DEFAULT")
        or config.param("CURRENCY_DEFAULT")
        or DEFAULT_CURRENCY
    )
    src_df = _read_source(spark, config)
    out_df = transform(src_df, currency_default=currency_default)
    rows_written = write_delta(
        out_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        mode="overwrite",
    )
    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_written,
        "rejected_rows": 0,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    spark_session = get_spark(app_name=MAPPING_NAME)
    try:
        metrics = run(spark_session, cfg)
        print(metrics)
    finally:
        spark_session.stop()
