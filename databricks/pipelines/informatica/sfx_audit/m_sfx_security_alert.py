"""PySpark + Delta Lake conversion of Informatica PowerCenter mapping m_SFX_SECURITY_ALERT.

Folder: SFX_AUDIT
Workflow: wf_SFX_AUDIT_DAILY
Session: s_m_SFX_SECURITY_ALERT (enabled)
Source: FF_SECURITY_ALERT ($PMSourceFileDir/audit/SECURITY_ALERT/$$LOAD_DATE.psv, pipe-delimited, no header)
Target: SFX_AUDIT.SECURITY_ALERT (upsert by ALERT_ID via DD_UPDATE + Update else Insert)
Rejects: DEFAULT1 router group routed to UPD_ALERT_UNKNOWN (DD_REJECT) -> security_alert21.bad
"""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    merge_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_SECURITY_ALERT"
FOLDER_NAME = "SFX_AUDIT"
WORKFLOW_NAME = "wf_SFX_AUDIT_DAILY"
SESSION_NAME = "s_m_SFX_SECURITY_ALERT"
SESSION_DISABLED = False

TARGET_SCHEMA = "sfx_audit"
TARGET_TABLE = "security_alert"
REJECT_NAME = "security_alert21.bad"

SOURCE_COLUMNS = (
    "ALERT_ID",
    "ACTOR_USER_ID",
    "DOCUMENT_ID",
    "ALERT_TS",
    "SEVERITY_CD",
    "STATUS_CD",
)

SOURCE_SCHEMA = StructType([StructField(c, StringType(), True) for c in SOURCE_COLUMNS])

TARGET_SCHEMA_STRUCT = StructType([
    StructField("ALERT_ID", LongType(), False),
    StructField("ACTOR_USER_ID", LongType(), True),
    StructField("DOCUMENT_ID", LongType(), True),
    StructField("ALERT_TS", TimestampType(), True),
    StructField("SEVERITY_CD", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
])


def _read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Read FF_SECURITY_ALERT flat file (pipe-delimited, SKIPROWS=0, QUOTE_CHARACTER=NONE)."""
    load_date = config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date
    file_path = Path(config.landing_dir) / "audit" / "SECURITY_ALERT" / f"{load_date}.psv"
    raw = (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "")
        .option("nullValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(file_path))
    )
    return raw.select(
        *[
            F.when(F.col(c) == F.lit(""), F.lit(None).cast(StringType()))
            .otherwise(F.col(c))
            .alias(c)
            for c in SOURCE_COLUMNS
        ]
    )


def _apply_exp_security_alert(df: DataFrame) -> DataFrame:
    """EXP_SECURITY_ALERT: type conversions, timestamp parse, and code normalization."""
    return df.select(
        F.trim(F.col("ALERT_ID")).cast(LongType()).alias("ALERT_ID"),
        F.trim(F.col("ACTOR_USER_ID")).cast(LongType()).alias("ACTOR_USER_ID"),
        F.trim(F.col("DOCUMENT_ID")).cast(LongType()).alias("DOCUMENT_ID"),
        F.to_timestamp(F.trim(F.col("ALERT_TS")), "yyyy-MM-dd HH:mm:ss").alias("ALERT_TS"),
        F.upper(F.trim(F.col("SEVERITY_CD"))).alias("SEVERITY_CD"),
        F.upper(F.trim(F.col("STATUS_CD"))).alias("STATUS_CD"),
    )


def _apply_exp_escalate(df: DataFrame) -> DataFrame:
    """EXP_ESCALATE: IIF(STATUS_CD = 'OPEN', 'ESCALATED', STATUS_CD) with PowerCenter NULL semantics."""
    return df.withColumn(
        "STATUS_CD",
        F.when(F.col("STATUS_CD") == F.lit("OPEN"), F.lit("ESCALATED")).otherwise(F.col("STATUS_CD")),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_SECURITY_ALERT and write results to Delta Lake."""
    # SQ_FF_SECURITY_ALERT -> EXP_SECURITY_ALERT
    sq_df = _read_source(spark, config)
    exp_df = _apply_exp_security_alert(sq_df).cache()
    try:
        rows_read = exp_df.count()

        # RTR_SEVERITY (PowerCenter NULL semantics: NULL condition evaluates to FALSE)
        is_critical = F.coalesce(F.col("SEVERITY_CD").isin("CRITICAL", "HIGH"), F.lit(False))
        is_standard = F.coalesce(F.col("SEVERITY_CD").isin("MEDIUM", "LOW"), F.lit(False))

        critical_df = _apply_exp_escalate(exp_df.filter(is_critical))
        standard_df = exp_df.filter(is_standard)
        unknown_df = exp_df.filter(~(is_critical | is_standard))

        # Split out any rows violating NOT NULL PRIMARY KEY (ALERT_ID)
        critical_valid = critical_df.filter(F.col("ALERT_ID").isNotNull())
        standard_valid = standard_df.filter(F.col("ALERT_ID").isNotNull())
        null_pk_rejects = critical_df.filter(F.col("ALERT_ID").isNull()).unionByName(
            standard_df.filter(F.col("ALERT_ID").isNull())
        )

        # TARGETLOADORDER 1: UPD_ALERT_CRITICAL (DD_UPDATE, Update else Insert = YES) -> SECURITY_ALERT
        critical_count = critical_valid.count()
        merge_delta(spark, critical_valid, config, TARGET_SCHEMA, TARGET_TABLE, key_cols=["ALERT_ID"])

        # TARGETLOADORDER 2: UPD_ALERT_STANDARD (DD_UPDATE, Update else Insert = YES) -> SECURITY_ALERT1
        standard_count = standard_valid.count()
        merge_delta(spark, standard_valid, config, TARGET_SCHEMA, TARGET_TABLE, key_cols=["ALERT_ID"])

        # TARGETLOADORDER 3: UPD_ALERT_UNKNOWN (DD_REJECT, Forward Rejected Rows = YES) -> SECURITY_ALERT2
        rejected_df = unknown_df.unionByName(null_pk_rejects)
        rejected_count = write_rejects(rejected_df, config, REJECT_NAME, mode="overwrite")

        return {
            "mapping": MAPPING_NAME,
            "folder": FOLDER_NAME,
            "workflow": WORKFLOW_NAME,
            "session": SESSION_NAME,
            "session_disabled": SESSION_DISABLED,
            "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
            "rows_read": rows_read,
            "critical_rows": critical_count,
            "standard_rows": standard_count,
            "rows_written": critical_count + standard_count,
            "rejected_rows": rejected_count,
        }
    finally:
        exp_df.unpersist()


if __name__ == "__main__":
    spark_session = get_spark(MAPPING_NAME)
    try:
        metrics = run(spark_session, PipelineConfig())
        print(json.dumps(metrics, indent=2))
    finally:
        spark_session.stop()
