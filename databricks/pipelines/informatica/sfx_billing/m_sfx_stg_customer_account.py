"""Informatica PowerCenter mapping m_SFX_STG_CUSTOMER_ACCOUNT (SFX_BILLING / wf_SFX_BILLING_DAILY).

Stages the pipe-delimited customer_account landing feed into SFX_BILLING.STG_CUSTOMER_ACCOUNT
with truncate-and-load semantics.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType

from databricks.common.runtime import PipelineConfig, get_spark, write_delta

MAPPING_NAME = "m_SFX_STG_CUSTOMER_ACCOUNT"
FOLDER_NAME = "SFX_BILLING"
WORKFLOW_NAME = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_STG_CUSTOMER_ACCOUNT"
SESSION_DISABLED = False

TARGET_SCHEMA = "sfx_billing"
TARGET_TABLE = "stg_customer_account"
SOURCE_AREA = "billing"
SOURCE_TABLE = "CUSTOMER_ACCOUNT"
DEFAULT_CURRENCY = "USD"

SOURCE_SCHEMA = StructType([
    StructField("CUSTOMER_ID", StringType(), True),
    StructField("OWNER_USER_ID", StringType(), True),
    StructField("ACCOUNT_NAME", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CURRENCY_CD", StringType(), True),
    StructField("CREATED_DT", StringType(), True),
    StructField("ACCOUNT_NUMBER", StringType(), True),
    StructField("COUNTRY_CD", StringType(), True),
    StructField("REGION_CD", StringType(), True),
])


def _read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Read FF_CUSTOMER_ACCOUNT flat file (pipe-delimited, no header, no quoting)."""
    load_date = config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date
    file_path = Path(config.landing_dir) / SOURCE_AREA / SOURCE_TABLE / f"{load_date}.psv"
    if not file_path.exists():
        raise FileNotFoundError(f"Source file not found: {file_path}")
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "\u0000")
        .option("nullValue", "")
        .option("emptyValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(file_path))
    )


def transform(df: DataFrame, currency_default: str = DEFAULT_CURRENCY) -> DataFrame:
    """Apply EXP_CUSTOMER_ACCOUNT expressions and project target STG_CUSTOMER_ACCOUNT columns."""
    return df.select(
        F.trim(F.col("CUSTOMER_ID")).cast(LongType()).alias("CUSTOMER_ID"),
        F.trim(F.col("OWNER_USER_ID")).cast(LongType()).alias("OWNER_USER_ID"),
        F.ltrim(F.rtrim(F.col("ACCOUNT_NAME"))).alias("ACCOUNT_NAME"),
        F.upper(F.ltrim(F.rtrim(F.col("STATUS_CD")))).alias("STATUS_CD"),
        F.coalesce(
            F.upper(F.ltrim(F.rtrim(F.col("CURRENCY_CD")))),
            F.lit(currency_default),
        ).alias("CURRENCY_CD"),
        F.to_date(F.trim(F.col("CREATED_DT")), "yyyy-MM-dd").alias("CREATED_DT"),
        F.upper(F.ltrim(F.rtrim(F.col("ACCOUNT_NUMBER")))).alias("ACCOUNT_NUMBER"),
        F.ltrim(F.rtrim(F.col("COUNTRY_CD"))).alias("COUNTRY_CD"),
        F.ltrim(F.rtrim(F.col("REGION_CD"))).alias("REGION_CD"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_STG_CUSTOMER_ACCOUNT and write SFX_BILLING.STG_CUSTOMER_ACCOUNT Delta table."""
    currency_default = (
        config.param("$$CURRENCY_DEFAULT")
        or config.param("CURRENCY_DEFAULT")
        or DEFAULT_CURRENCY
    )
    src_df = _read_source(spark, config)
    out_df = transform(src_df, currency_default=currency_default)

    # Session s_m_SFX_STG_CUSTOMER_ACCOUNT sets Truncate target table option = YES, Insert = YES.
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
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_written,
        "rejected_rows": 0,
    }


def main() -> None:
    params: dict[str, str] = {}
    if "CURRENCY_DEFAULT" in os.environ:
        params["$$CURRENCY_DEFAULT"] = os.environ["CURRENCY_DEFAULT"]
    config = PipelineConfig(
        delta_root=os.environ.get("DATABRICKS_DELTA_ROOT", PipelineConfig().delta_root),
        landing_dir=os.environ.get("LANDING_DIR", PipelineConfig().landing_dir),
        load_date=os.environ.get("LOAD_DATE", PipelineConfig().load_date),
        params=params,
    )
    spark = get_spark(MAPPING_NAME)
    try:
        metrics = run(spark, config)
        print(json.dumps(metrics))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
