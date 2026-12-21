"""PySpark + Delta Lake conversion of Informatica mapping m_SFX_PAYMENT.

Folder:   SFX_BILLING
Workflow: wf_SFX_BILLING_DAILY
Session:  s_m_SFX_PAYMENT (enabled, Treat source rows as = Update, Update else Insert = YES, Truncate = NO)
Source:   FF_PAYMENT ($PMSourceFileDir/billing/PAYMENT/$$LOAD_DATE.psv, pipe-delimited, no header)
Target:   SFX_BILLING.PAYMENT (PK: PAYMENT_ID)
"""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, LongType, StringType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    merge_delta,
    read_delta,
)

MAPPING_NAME = "m_SFX_PAYMENT"
FOLDER_NAME = "SFX_BILLING"
WORKFLOW_NAME = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_PAYMENT"
SESSION_DISABLED = False
TARGET_SCHEMA = "SFX_BILLING"
TARGET_TABLE = "PAYMENT"
PRIMARY_KEYS = ("PAYMENT_ID",)

FF_PAYMENT_SCHEMA = StructType([
    StructField("PAYMENT_ID", StringType(), True),
    StructField("INVOICE_ID", StringType(), True),
    StructField("CUSTOMER_ID", StringType(), True),
    StructField("PAYMENT_DT", StringType(), True),
    StructField("AMOUNT", StringType(), True),
    StructField("METHOD_CD", StringType(), True),
    StructField("PAYMENT_REFERENCE", StringType(), True),
])


def _read_ff_payment(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    load_date = config.param("$$LOAD_DATE") or config.load_date
    file_path = Path(config.landing_dir) / "billing" / "PAYMENT" / f"{load_date}.psv"
    if not file_path.exists():
        raise FileNotFoundError(f"Source file not found: {file_path}")
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "\u0000")
        .option("nullValue", "")
        .schema(FF_PAYMENT_SCHEMA)
        .csv(str(file_path))
    )


def _transform(df: DataFrame) -> DataFrame:
    # EXP_PAYMENT: PowerCenter type conversions, rounding (HALF_UP), trimming, and uppercasing.
    exp_df = df.select(
        F.trim(F.col("PAYMENT_ID")).cast(LongType()).alias("PAYMENT_ID"),
        F.trim(F.col("INVOICE_ID")).cast(LongType()).alias("INVOICE_ID"),
        F.trim(F.col("CUSTOMER_ID")).cast(LongType()).alias("CUSTOMER_ID"),
        F.to_date(F.trim(F.col("PAYMENT_DT")), "yyyy-MM-dd").alias("PAYMENT_DT"),
        F.round(F.trim(F.col("AMOUNT")).cast(DecimalType(18, 6)), 2).cast(DecimalType(14, 2)).alias("AMOUNT"),
        F.upper(F.trim(F.col("METHOD_CD"))).alias("METHOD_CD"),
        F.trim(F.col("PAYMENT_REFERENCE")).alias("PAYMENT_REFERENCE"),
    )

    # FIL_PAYMENT: NOT ISNULL(PAYMENT_ID) AND NOT ISNULL(AMOUNT)
    return exp_df.filter(F.col("PAYMENT_ID").isNotNull() & F.col("AMOUNT").isNotNull())


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_PAYMENT and upsert into SFX_BILLING.PAYMENT."""
    src_df = _read_ff_payment(spark, config)
    target_df = _transform(src_df)
    rows_staged = target_df.count()

    # s_m_SFX_PAYMENT: Treat source rows as = Update, Update else Insert = YES, Truncate = NO.
    merge_delta(
        spark,
        target_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        key_cols=PRIMARY_KEYS,
    )

    total_rows = read_delta(spark, config, TARGET_SCHEMA, TARGET_TABLE).count()
    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_staged,
        "total_target_rows": total_rows,
        "rejected_rows": 0,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    spark_session = get_spark(app_name=MAPPING_NAME)
    try:
        metrics = run(spark_session, cfg)
        print(json.dumps(metrics))
    finally:
        spark_session.stop()
