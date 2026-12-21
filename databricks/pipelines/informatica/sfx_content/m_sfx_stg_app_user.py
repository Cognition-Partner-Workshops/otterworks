"""Databricks PySpark + Delta Lake port of Informatica mapping m_SFX_STG_APP_USER.

Folder:   SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session:  s_m_SFX_STG_APP_USER
Source:   FF_APP_USER ($PMSourceFileDir/users/APP_USER/$$LOAD_DATE.psv, pipe-delimited, no header)
Target:   SFX_USERS.STG_APP_USER (Truncate target table = YES, Treat source rows as = Insert)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType

from databricks.common.runtime import PipelineConfig, get_spark, write_delta

MAPPING_NAME = "m_SFX_STG_APP_USER"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_STG_APP_USER"
SESSION_DISABLED = False

SOURCE_AREA = "users"
SOURCE_TABLE = "APP_USER"
TARGET_SCHEMA = "sfx_users"
TARGET_TABLE = "stg_app_user"
REJECT_FILE = "stg_app_user1.bad"

FF_APP_USER_SCHEMA = StructType([
    StructField("USER_ID", StringType(), True),
    StructField("DISPLAY_NAME", StringType(), True),
    StructField("EMAIL", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CREATED_DT", StringType(), True),
])


def _resolve_load_date(config: PipelineConfig) -> str:
    return (
        config.param("$$LOAD_DATE")
        or config.param("LOAD_DATE")
        or config.load_date
    )


def _read_ff_app_user(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Read FF_APP_USER flat file matching PowerCenter FLATFILE attributes (DELIMITERS=|, SKIPROWS=0, QUOTE=NONE)."""
    load_date = _resolve_load_date(config)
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
        .schema(FF_APP_USER_SCHEMA)
        .csv(str(file_path))
    )


def transform(source_df: DataFrame) -> DataFrame:
    """Apply SQ_FF_APP_USER and EXP_APP_USER transformations."""
    # SQ_FF_APP_USER: pass-through of USER_ID, DISPLAY_NAME, EMAIL, STATUS_CD, CREATED_DT
    # EXP_APP_USER:
    #   o_USER_ID      = TO_BIGINT(USER_ID)
    #   o_DISPLAY_NAME = LTRIM(RTRIM(DISPLAY_NAME))
    #   o_EMAIL        = LOWER(LTRIM(RTRIM(EMAIL)))
    #   o_STATUS_CD    = UPPER(LTRIM(RTRIM(STATUS_CD)))
    #   o_CREATED_DT   = TO_DATE(CREATED_DT, 'YYYY-MM-DD')
    return source_df.select(
        F.trim(F.col("USER_ID")).cast(LongType()).alias("USER_ID"),
        F.ltrim(F.rtrim(F.col("DISPLAY_NAME"))).alias("DISPLAY_NAME"),
        F.lower(F.ltrim(F.rtrim(F.col("EMAIL")))).alias("EMAIL"),
        F.upper(F.ltrim(F.rtrim(F.col("STATUS_CD")))).alias("STATUS_CD"),
        F.to_date(F.trim(F.col("CREATED_DT")), "yyyy-MM-dd").alias("CREATED_DT"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_STG_APP_USER and write SFX_USERS.STG_APP_USER as a Delta table."""
    source_df = _read_ff_app_user(spark, config)
    rows_read = source_df.count()

    target_df = transform(source_df)

    # Session s_m_SFX_STG_APP_USER: Truncate target table option = YES, Treat source rows as = Insert
    rows_written = write_delta(
        target_df,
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
        "rows_read": rows_read,
        "rows_written": rows_written,
        "rejected_rows": 0,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    session = get_spark(MAPPING_NAME)
    try:
        metrics = run(session, cfg)
        print(json.dumps(metrics, indent=2))
    finally:
        session.stop()
