"""PySpark + Delta Lake implementation of Informatica mapping m_SFX_AUDIT_EVENT.

Folder:   SFX_AUDIT
Workflow: wf_SFX_AUDIT_DAILY
Session:  s_m_SFX_AUDIT_EVENT (enabled)
Source:   SFX_AUDIT.STG_AUDIT_EVENT (Relational Reader)
Target:   SFX_AUDIT.AUDIT_EVENT (Relational Writer, Update else Insert, no truncate)
"""

from __future__ import annotations

import json

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    merge_delta,
    read_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_AUDIT_EVENT"
FOLDER_NAME = "SFX_AUDIT"
WORKFLOW_NAME = "wf_SFX_AUDIT_DAILY"
SESSION_NAME = "s_m_SFX_AUDIT_EVENT"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_audit"
SOURCE_TABLE = "stg_audit_event"
TARGET_SCHEMA = "sfx_audit"
TARGET_TABLE = "audit_event"
REJECT_NAME = "audit_event1.bad"

TARGET_DDL_SCHEMA = StructType(
    [
        StructField("EVENT_ID", LongType(), False),
        StructField("ACTOR_USER_ID", LongType(), True),
        StructField("DOCUMENT_ID", LongType(), True),
        StructField("CUSTOMER_ID", LongType(), True),
        StructField("EVENT_TS", TimestampType(), True),
        StructField("EVENT_TYPE", StringType(), True),
        StructField("DETAILS", StringType(), True),
    ]
)


def transform(stg_df: DataFrame) -> DataFrame:
    """Apply SQ_STG_AUDIT_EVENT and EXP_STANDARDISE with PowerCenter null semantics."""
    # PowerCenter 2-arg IIF(cond, true_val) defaults to 0 for numeric ports when cond is FALSE or NULL.
    o_document_id = (
        F.when(F.col("DOCUMENT_ID") > F.lit(0), F.col("DOCUMENT_ID"))
        .otherwise(F.lit(0))
        .cast(LongType())
    )
    o_customer_id = (
        F.when(F.col("CUSTOMER_ID") > F.lit(0), F.col("CUSTOMER_ID"))
        .otherwise(F.lit(0))
        .cast(LongType())
    )

    norm_event_type = F.upper(F.trim(F.col("EVENT_TYPE")))
    trimmed_details = F.trim(F.col("DETAILS"))

    # PowerCenter `||` treats NULL operands as empty string; `' by user '` is non-null so result is never NULL.
    fallback_details = F.concat(
        F.coalesce(norm_event_type, F.lit("")),
        F.lit(" by user "),
        F.coalesce(F.col("ACTOR_USER_ID").cast(StringType()), F.lit("")),
    )
    o_details = F.when(
        F.col("DETAILS").isNull() | (trimmed_details == F.lit("")),
        fallback_details,
    ).otherwise(trimmed_details)

    return stg_df.select(
        F.col("EVENT_ID").cast(LongType()).alias("EVENT_ID"),
        F.col("ACTOR_USER_ID").cast(LongType()).alias("ACTOR_USER_ID"),
        o_document_id.alias("DOCUMENT_ID"),
        o_customer_id.alias("CUSTOMER_ID"),
        F.col("EVENT_TS").cast(TimestampType()).alias("EVENT_TS"),
        F.substring(norm_event_type, 1, 12).alias("EVENT_TYPE"),
        F.substring(o_details, 1, 160).alias("DETAILS"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_AUDIT_EVENT against local Delta Lake tables."""
    stg_df = read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE)
    transformed = transform(stg_df)

    rejects_df = transformed.filter(F.col("EVENT_ID").isNull())
    rejected_rows = rejects_df.count()
    if rejected_rows > 0:
        write_rejects(rejects_df, config, REJECT_NAME)

    valid_df = transformed.filter(F.col("EVENT_ID").isNotNull())

    # Deduplicate same-key rows within a batch (last row wins, matching sequential PowerCenter upsert).
    dedup_window = Window.partitionBy("EVENT_ID").orderBy(F.monotonically_increasing_id().desc())
    deduped_df = (
        valid_df.withColumn("_rn", F.row_number().over(dedup_window))
        .filter(F.col("_rn") == 1)
        .drop("_rn")
    )

    rows_written = deduped_df.count()
    # Session s_m_SFX_AUDIT_EVENT: Treat source rows as=Update, Update else Insert=YES, Truncate=NO.
    merge_delta(
        spark,
        deduped_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        key_cols=["EVENT_ID"],
    )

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
        metrics = run(spark_session, cfg)
        print(json.dumps(metrics, indent=2))
    finally:
        spark_session.stop()
