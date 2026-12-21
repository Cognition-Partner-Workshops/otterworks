"""Databricks PySpark + Delta Lake conversion of Informatica mapping m_SFX_ROLE_GRANT.

Folder:   SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session:  s_m_SFX_ROLE_GRANT (enabled, Truncate target table = YES, Treat source rows as = Insert)
Source:   FF_ROLE_GRANT ($PMSourceFileDir/users/ROLE_GRANT/$$LOAD_DATE.psv, pipe-delimited, no header)
Target:   SFX_USERS.ROLE_GRANT (GRANT_ID PK, USER_ID, ROLE_CD CHAR(12), GRANTED_DT DATE)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, DecimalType, LongType, StringType, StructField, StructType

from databricks.common.runtime import PipelineConfig, get_spark, write_delta, write_rejects

MAPPING_NAME = "m_SFX_ROLE_GRANT"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_ROLE_GRANT"
SESSION_DISABLED = False

TARGET_SCHEMA = "sfx_users"
TARGET_TABLE = "role_grant"
REJECT_NAME = "role_grant1"

SOURCE_SCHEMA = StructType([
    StructField("GRANT_ID", StringType(), True),
    StructField("USER_ID", StringType(), True),
    StructField("ROLE_CD", StringType(), True),
    StructField("GRANTED_DT", StringType(), True),
])


def _to_bigint(col: Column) -> Column:
    """PowerCenter TO_BIGINT: trims whitespace, parses numeric strings (truncating decimals), NULL on blank."""
    trimmed = F.trim(col)
    return F.when(trimmed.isNull() | (trimmed == ""), F.lit(None).cast(LongType())).otherwise(
        trimmed.cast(DecimalType(38, 10)).cast(LongType())
    )


def _to_date_ymd(col: Column) -> Column:
    """PowerCenter TO_DATE(val, 'YYYY-MM-DD'): NULL on blank or invalid date."""
    trimmed = F.trim(col)
    return F.when(trimmed.isNull() | (trimmed == ""), F.lit(None).cast(DateType())).otherwise(
        F.to_date(trimmed, "yyyy-MM-dd")
    )


def _read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    load_date = config.param("$$LOAD_DATE") or config.load_date
    source_path = Path(config.landing_dir) / "users" / "ROLE_GRANT" / f"{load_date}.psv"
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "\u0000")
        .option("nullValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(source_path))
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_ROLE_GRANT and persist SFX_USERS.ROLE_GRANT as a Delta Lake table."""
    raw_df = _read_source(spark, config)

    # SQ_FF_ROLE_GRANT: Source Qualifier port precision coercion (string 20, 20, 12, 10)
    sq_df = raw_df.select(
        F.substring(F.col("GRANT_ID"), 1, 20).alias("GRANT_ID"),
        F.substring(F.col("USER_ID"), 1, 20).alias("USER_ID"),
        F.substring(F.col("ROLE_CD"), 1, 12).alias("ROLE_CD"),
        F.substring(F.col("GRANTED_DT"), 1, 10).alias("GRANTED_DT"),
    )

    # EXP_ROLE_GRANT: Expression port conversions and string normalization
    exp_df = sq_df.select(
        F.col("GRANT_ID").alias("_raw_grant_id"),
        F.col("USER_ID").alias("_raw_user_id"),
        F.col("GRANTED_DT").alias("_raw_granted_dt"),
        _to_bigint(F.col("GRANT_ID")).alias("o_GRANT_ID"),
        _to_bigint(F.col("USER_ID")).alias("o_USER_ID"),
        F.substring(F.upper(F.trim(F.col("ROLE_CD"))), 1, 12).alias("o_ROLE_CD"),
        _to_date_ymd(F.col("GRANTED_DT")).alias("o_GRANTED_DT"),
    )

    # Identify transformation errors (non-blank input failed conversion) or NOT NULL PK violation on GRANT_ID
    has_grant_id_err = (
        F.col("_raw_grant_id").isNotNull()
        & (F.trim(F.col("_raw_grant_id")) != "")
        & F.col("o_GRANT_ID").isNull()
    )
    has_user_id_err = (
        F.col("_raw_user_id").isNotNull()
        & (F.trim(F.col("_raw_user_id")) != "")
        & F.col("o_USER_ID").isNull()
    )
    has_granted_dt_err = (
        F.col("_raw_granted_dt").isNotNull()
        & (F.trim(F.col("_raw_granted_dt")) != "")
        & F.col("o_GRANTED_DT").isNull()
    )
    is_rejected = has_grant_id_err | has_user_id_err | has_granted_dt_err | F.col("o_GRANT_ID").isNull()

    target_cols = [
        F.col("o_GRANT_ID").cast(LongType()).alias("GRANT_ID"),
        F.col("o_USER_ID").cast(LongType()).alias("USER_ID"),
        F.col("o_ROLE_CD").cast(StringType()).alias("ROLE_CD"),
        F.col("o_GRANTED_DT").cast(DateType()).alias("GRANTED_DT"),
    ]

    valid_df = exp_df.filter(~is_rejected).select(*target_cols)
    reject_df = exp_df.filter(is_rejected).select(*target_cols)

    # Session s_m_SFX_ROLE_GRANT: Truncate target table option = YES, Treat source rows as = Insert
    rows_written = write_delta(valid_df, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
    rejected_rows = reject_df.count()
    if rejected_rows > 0:
        write_rejects(reject_df, config, REJECT_NAME, mode="overwrite")

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_written,
        "rejected_rows": rejected_rows,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    spark_session = get_spark(MAPPING_NAME)
    try:
        result = run(spark_session, cfg)
        print(json.dumps(result, indent=2))
    finally:
        spark_session.stop()
