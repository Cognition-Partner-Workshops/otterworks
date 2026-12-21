"""PySpark + Delta Lake conversion of Informatica mapping m_SFX_STG_AUDIT_EVENT.

Folder:   SFX_AUDIT
Workflow: wf_SFX_AUDIT_DAILY
Session:  s_m_SFX_STG_AUDIT_EVENT (enabled)
Source:   Flat File FF_AUDIT_EVENT ($PMSourceFileDir/audit/AUDIT_EVENT/$$LOAD_DATE.psv)
Target:   SFX_AUDIT.STG_AUDIT_EVENT (Truncate target table = YES, Treat source rows as = Insert)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    write_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_STG_AUDIT_EVENT"
FOLDER_NAME = "SFX_AUDIT"
WORKFLOW_NAME = "wf_SFX_AUDIT_DAILY"
SESSION_NAME = "s_m_SFX_STG_AUDIT_EVENT"
SESSION_DISABLED = False
TARGET_SCHEMA = "sfx_audit"
TARGET_TABLE = "stg_audit_event"
REJECT_NAME = "stg_audit_event1"

SOURCE_SCHEMA = StructType([
    StructField("EVENT_ID", StringType(), True),
    StructField("ACTOR_USER_ID", StringType(), True),
    StructField("DOCUMENT_ID", StringType(), True),
    StructField("CUSTOMER_ID", StringType(), True),
    StructField("EVENT_TS", StringType(), True),
    StructField("EVENT_TYPE", StringType(), True),
    StructField("DETAILS", StringType(), True),
])

TARGET_SCHEMA_STRUCT = StructType([
    StructField("EVENT_ID", LongType(), True),
    StructField("ACTOR_USER_ID", LongType(), True),
    StructField("DOCUMENT_ID", LongType(), True),
    StructField("CUSTOMER_ID", LongType(), True),
    StructField("EVENT_TS", TimestampType(), True),
    StructField("EVENT_TYPE", StringType(), True),
    StructField("DETAILS", StringType(), True),
])


def _pc_to_bigint(col: Column) -> Column:
    """PowerCenter TO_BIGINT: NULL -> NULL, strips whitespace, truncates leading numeric token to BIGINT."""
    extracted = F.regexp_extract(F.trim(col), r"^([-+]?\d+)(?:\.\d*)?", 1)
    return F.when(col.isNull(), F.lit(None).cast(LongType())).when(
        extracted != F.lit(""), extracted.cast(LongType())
    )


def _pc_to_timestamp(col: Column) -> Column:
    """PowerCenter TO_DATE(s, 'YYYY-MM-DD HH24:MI:SS'): NULL -> NULL, invalid -> NULL (rejected)."""
    return F.when(col.isNull(), F.lit(None).cast(TimestampType())).otherwise(
        F.to_timestamp(F.trim(col), "yyyy-MM-dd HH:mm:ss")
    )


def _pc_trim_varchar(col: Column, precision: int = 200) -> Column:
    """PowerCenter LTRIM(RTRIM(s)) bounded to target VARCHAR precision."""
    return F.substring(F.ltrim(F.rtrim(col)), 1, precision)


def _read_source_flatfile(spark: SparkSession, config: PipelineConfig, load_date: str) -> DataFrame:
    """Read FF_AUDIT_EVENT pipe-delimited flat file (SKIPROWS=0, QUOTE_CHARACTER=NONE)."""
    file_path = Path(config.landing_dir) / "audit" / "AUDIT_EVENT" / f"{load_date}.psv"
    if not file_path.exists():
        raise FileNotFoundError(f"Source flat file not found: {file_path}")
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "\u0000")
        .option("nullValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(file_path))
    )


def transform(raw_df: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Apply SQ_FF_AUDIT_EVENT and EXP_AUDIT_EVENT transformations.

    Returns (valid_df, rejected_df) where rows failing TO_BIGINT or TO_DATE
    (DEFAULTVALUE = ERROR('transformation error')) are routed to rejected_df.
    """
    converted = raw_df.select(
        F.col("EVENT_ID").alias("_raw_EVENT_ID"),
        F.col("ACTOR_USER_ID").alias("_raw_ACTOR_USER_ID"),
        F.col("DOCUMENT_ID").alias("_raw_DOCUMENT_ID"),
        F.col("CUSTOMER_ID").alias("_raw_CUSTOMER_ID"),
        F.col("EVENT_TS").alias("_raw_EVENT_TS"),
        _pc_to_bigint(F.col("EVENT_ID")).alias("EVENT_ID"),
        _pc_to_bigint(F.col("ACTOR_USER_ID")).alias("ACTOR_USER_ID"),
        _pc_to_bigint(F.col("DOCUMENT_ID")).alias("DOCUMENT_ID"),
        _pc_to_bigint(F.col("CUSTOMER_ID")).alias("CUSTOMER_ID"),
        _pc_to_timestamp(F.col("EVENT_TS")).alias("EVENT_TS"),
        _pc_trim_varchar(F.col("EVENT_TYPE"), 200).alias("EVENT_TYPE"),
        _pc_trim_varchar(F.col("DETAILS"), 200).alias("DETAILS"),
    )

    has_error = (
        (F.col("_raw_EVENT_ID").isNotNull() & F.col("EVENT_ID").isNull())
        | (F.col("_raw_ACTOR_USER_ID").isNotNull() & F.col("ACTOR_USER_ID").isNull())
        | (F.col("_raw_DOCUMENT_ID").isNotNull() & F.col("DOCUMENT_ID").isNull())
        | (F.col("_raw_CUSTOMER_ID").isNotNull() & F.col("CUSTOMER_ID").isNull())
        | (F.col("_raw_EVENT_TS").isNotNull() & F.col("EVENT_TS").isNull())
    )

    target_cols = [field.name for field in TARGET_SCHEMA_STRUCT.fields]
    valid_df = converted.filter(~has_error).select(*target_cols)
    rejected_df = converted.filter(has_error).select(
        F.col("_raw_EVENT_ID").alias("EVENT_ID"),
        F.col("_raw_ACTOR_USER_ID").alias("ACTOR_USER_ID"),
        F.col("_raw_DOCUMENT_ID").alias("DOCUMENT_ID"),
        F.col("_raw_CUSTOMER_ID").alias("CUSTOMER_ID"),
        F.col("_raw_EVENT_TS").alias("EVENT_TS"),
        F.col("EVENT_TYPE"),
        F.col("DETAILS"),
    )
    return valid_df, rejected_df


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_STG_AUDIT_EVENT and write SFX_AUDIT.STG_AUDIT_EVENT to Delta Lake."""
    load_date = config.param("$$LOAD_DATE") or config.load_date
    raw_df = _read_source_flatfile(spark, config, load_date)
    valid_df, rejected_df = transform(raw_df)

    # Session attribute: Truncate target table option = YES, Treat source rows as = Insert
    rows_written = write_delta(
        valid_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        mode="overwrite",
    )

    rejected_rows = rejected_df.count()
    if rejected_rows > 0:
        write_rejects(rejected_df, config, REJECT_NAME, mode="overwrite")

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "load_date": load_date,
        "target_table": f"{TARGET_SCHEMA.upper()}.{TARGET_TABLE.upper()}",
        "rows_written": rows_written,
        "rejected_rows": rejected_rows,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    spark_session = get_spark(MAPPING_NAME)
    try:
        metrics = run(spark_session, cfg)
        print(json.dumps(metrics, indent=2))
    finally:
        spark_session.stop()
