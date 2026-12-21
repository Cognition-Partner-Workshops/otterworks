"""PySpark + Delta Lake conversion of Informatica mapping m_SFX_LOGIN_EVENT.

Folder: SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session: s_m_SFX_LOGIN_EVENT (enabled)
Source: FF_LOGIN_EVENT ($PMSourceFileDir/users/LOGIN_EVENT/$$LOAD_DATE.psv)
Targets: LOGIN_EVENT, LOGIN_EVENT1 -> SFX_USERS.LOGIN_EVENT (Update else Insert on LOGIN_ID)
"""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    get_spark,
    merge_delta,
    write_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_LOGIN_EVENT"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_LOGIN_EVENT"
SESSION_DISABLED = False

TARGET_SCHEMA = "sfx_users"
TARGET_TABLE = "login_event"
TARGET_COLS = ["LOGIN_ID", "USER_ID", "LOGIN_TS", "RESULT_CD", "CLIENT_TYPE"]

SOURCE_SCHEMA = StructType([
    StructField("LOGIN_ID", StringType(), True),
    StructField("USER_ID", StringType(), True),
    StructField("LOGIN_TS", StringType(), True),
    StructField("RESULT_CD", StringType(), True),
    StructField("CLIENT_TYPE", StringType(), True),
])

TARGET_SCHEMA_STRUCT = StructType([
    StructField("LOGIN_ID", LongType(), False),
    StructField("USER_ID", LongType(), True),
    StructField("LOGIN_TS", TimestampType(), True),
    StructField("RESULT_CD", StringType(), True),
    StructField("CLIENT_TYPE", StringType(), True),
])

FAILURE_RESULT_CODES = ("FAILED", "LOCKED", "MFA_FAILED")


def _read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Read FF_LOGIN_EVENT pipe-delimited flat file (SKIPROWS=0, QUOTE_CHARACTER=NONE)."""
    load_date = config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date
    source_path = Path(config.landing_dir) / "users" / "LOGIN_EVENT" / f"{load_date}.psv"
    if not source_path.exists():
        raise FileNotFoundError(f"FR_3000: Error opening source file [{source_path}]")
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "")
        .option("nullValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(source_path))
        .withColumn("_row_order", F.monotonically_increasing_id())
    )


def _exp_login_event(df: DataFrame) -> DataFrame:
    """Apply EXP_LOGIN_EVENT expressions and drop rows with transformation errors."""
    parsed = df.select(
        F.col("_row_order"),
        F.col("LOGIN_ID").alias("_raw_login_id"),
        F.col("USER_ID").alias("_raw_user_id"),
        F.col("LOGIN_TS").alias("_raw_login_ts"),
        F.trim(F.col("LOGIN_ID")).cast(LongType()).alias("LOGIN_ID"),
        F.trim(F.col("USER_ID")).cast(LongType()).alias("USER_ID"),
        F.to_timestamp(F.trim(F.col("LOGIN_TS")), "yyyy-MM-dd HH:mm:ss").alias("LOGIN_TS"),
        F.substring(F.upper(F.trim(F.col("RESULT_CD"))), 1, 12).alias("RESULT_CD"),
        F.substring(F.upper(F.trim(F.col("CLIENT_TYPE"))), 1, 12).alias("CLIENT_TYPE"),
    )

    # PowerCenter DEFAULTVALUE="ERROR('transformation error')" drops rows failing conversion.
    conversion_ok = (
        (F.col("_raw_login_id").isNull() | F.col("LOGIN_ID").isNotNull())
        & (F.col("_raw_user_id").isNull() | F.col("USER_ID").isNotNull())
        & (F.col("_raw_login_ts").isNull() | F.col("LOGIN_TS").isNotNull())
    )
    return parsed.filter(conversion_ok).select("_row_order", *TARGET_COLS)


def _dedup_latest_by_pk(df: DataFrame) -> DataFrame:
    """Keep last row per LOGIN_ID to mirror PowerCenter sequential Update-else-Insert."""
    w = Window.partitionBy("LOGIN_ID").orderBy(F.col("_row_order").desc())
    return (
        df.withColumn("_rn", F.row_number().over(w))
        .filter(F.col("_rn") == 1)
        .select(*TARGET_COLS)
    )


def _upsert_branch(
    spark: SparkSession,
    branch_df: DataFrame,
    config: PipelineConfig,
    reject_name: str,
) -> tuple[int, int]:
    """Write rejects (NULL PK) and upsert valid rows into SFX_USERS.LOGIN_EVENT."""
    invalid_df = branch_df.filter(F.col("LOGIN_ID").isNull()).select(*TARGET_COLS)
    rejected = 0
    if invalid_df.limit(1).count() > 0:
        rejected = write_rejects(invalid_df, config, reject_name, mode="overwrite")

    valid_df = _dedup_latest_by_pk(branch_df.filter(F.col("LOGIN_ID").isNotNull()))
    written = valid_df.count()
    if written > 0:
        merge_delta(
            spark,
            valid_df,
            config,
            TARGET_SCHEMA,
            TARGET_TABLE,
            key_cols=["LOGIN_ID"],
        )
    return written, rejected


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_LOGIN_EVENT and return execution metrics."""
    src_df = _read_source(spark, config)
    source_rows = src_df.count()

    exp_df = _exp_login_event(src_df).cache()
    try:
        # RTR_LOGIN_RESULT:
        # - SUCCESS (order 2): RESULT_CD = 'SUCCESS' -> target instance LOGIN_EVENT (load order 1)
        # - FAILURE (order 3): RESULT_CD IN ('FAILED', 'LOCKED', 'MFA_FAILED') -> LOGIN_EVENT1 (load order 2)
        # - DEFAULT1 (order 4): unconnected -> dropped (NULL RESULT_CD evaluates FALSE in both user groups)
        success_cond = F.col("RESULT_CD") == F.lit("SUCCESS")
        failure_cond = F.col("RESULT_CD").isin(*FAILURE_RESULT_CODES)

        success_df = exp_df.filter(success_cond)
        failure_df = exp_df.filter(failure_cond)
        default_dropped_rows = exp_df.filter(~F.coalesce(success_cond, F.lit(False)) & ~F.coalesce(failure_cond, F.lit(False))).count()

        # TARGETLOADORDER: 1 = LOGIN_EVENT (SUCCESS), 2 = LOGIN_EVENT1 (FAILURE)
        success_written, success_rejected = _upsert_branch(spark, success_df, config, "login_event1.bad")
        failure_written, failure_rejected = _upsert_branch(spark, failure_df, config, "login_event11.bad")

        if not delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
            empty_df = spark.createDataFrame([], TARGET_SCHEMA_STRUCT)
            write_delta(empty_df, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
    finally:
        exp_df.unpersist()

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "source_rows": source_rows,
        "success_rows": success_written,
        "failure_rows": failure_written,
        "default_dropped_rows": default_dropped_rows,
        "rows_written": success_written + failure_written,
        "rejected_rows": success_rejected + failure_rejected,
    }


if __name__ == "__main__":
    spark_session = get_spark(MAPPING_NAME)
    try:
        result = run(spark_session, PipelineConfig())
        print(json.dumps(result, indent=2))
    finally:
        spark_session.stop()
