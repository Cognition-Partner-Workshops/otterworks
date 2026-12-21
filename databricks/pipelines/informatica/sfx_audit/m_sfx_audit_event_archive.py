"""Databricks PySpark + Delta Lake conversion of Informatica mapping m_SFX_AUDIT_EVENT_ARCHIVE.

Folder:   SFX_AUDIT
Workflow: wf_SFX_AUDIT_DAILY
Session:  s_m_SFX_AUDIT_EVENT_ARCHIVE (ISENABLED="NO" in wf_SFX_AUDIT_DAILY.XML)

Source:   SFX_AUDIT.AUDIT_EVENT
Target:   SFX_AUDIT.AUDIT_EVENT_ARCHIVE (Insert, Truncate=NO, Reject=audit_event_archive1.bad)

Transformations:
  - SQ_AUDIT_EVENT: Source Qualifier with filter
        AUDIT_EVENT.EVENT_TS < CURRENT_DATE - $$ARCHIVE_DAYS
    (XML mapping default $$ARCHIVE_DAYS=730; workflow override=730;
     session override in sfx_d1110_daily.par=2555).
  - SEQ_AUDIT_ARCHIVE: Sequence Generator (Start=1, Increment=1, Reset=NO, Cycle=NO)
    feeding AUDIT_EVENT_ARCHIVE.ARCHIVE_ID.
"""

from __future__ import annotations

import json
import os
from typing import Any

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from databricks.common.runtime import (
    PipelineConfig,
    allocate_sequence_start,
    delta_exists,
    get_spark,
    read_delta,
    write_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_AUDIT_EVENT_ARCHIVE"
FOLDER_NAME = "SFX_AUDIT"
WORKFLOW_NAME = "wf_SFX_AUDIT_DAILY"
SESSION_NAME = "s_m_SFX_AUDIT_EVENT_ARCHIVE"
SESSION_DISABLED = True

SOURCE_SCHEMA = "sfx_audit"
SOURCE_TABLE = "audit_event"
TARGET_SCHEMA_NAME = "sfx_audit"
TARGET_TABLE_NAME = "audit_event_archive"
REJECT_NAME = "audit_event_archive1.bad"

SEQ_NAME = f"{FOLDER_NAME}.{MAPPING_NAME}.SEQ_AUDIT_ARCHIVE"
SEQ_START_VALUE = 1
SEQ_INCREMENT = 1
SEQ_END_VALUE = 9223372036854775807

# Session-level override from etl/informatica/params/sfx_d1110_daily.par
# ([SFX_AUDIT.WF:wf_SFX_AUDIT_DAILY.ST:s_m_SFX_AUDIT_EVENT_ARCHIVE] $$ARCHIVE_DAYS=2555).
# Mapping XML default is 730; workflow override is 730.
DEFAULT_ARCHIVE_DAYS = 2555

TARGET_SCHEMA = StructType(
    [
        StructField("ARCHIVE_ID", LongType(), True),
        StructField("ACTOR_USER_ID", LongType(), True),
        StructField("DOCUMENT_ID", LongType(), True),
        StructField("EVENT_TS", TimestampType(), True),
        StructField("EVENT_TYPE", StringType(), True),
        StructField("DETAILS", StringType(), True),
    ]
)

TARGET_COLUMNS = [f.name for f in TARGET_SCHEMA.fields]


def _resolve_archive_days(config: PipelineConfig) -> int:
    raw = config.param("$$ARCHIVE_DAYS")
    if raw is None:
        raw = config.param("ARCHIVE_DAYS")
    if raw is None:
        return DEFAULT_ARCHIVE_DAYS
    return int(raw)


def _select_aged_events(src_df: DataFrame, archive_days: int) -> DataFrame:
    """Apply SQ_AUDIT_EVENT projection, CHAR trailing-blank trim, and Source Filter."""
    cutoff_ts = F.date_sub(F.current_date(), archive_days).cast(TimestampType())
    return (
        src_df.select(
            F.col("EVENT_ID").cast(LongType()).alias("EVENT_ID"),
            F.col("ACTOR_USER_ID").cast(LongType()).alias("ACTOR_USER_ID"),
            F.col("DOCUMENT_ID").cast(LongType()).alias("DOCUMENT_ID"),
            F.col("EVENT_TS").cast(TimestampType()).alias("EVENT_TS"),
            F.substring(F.rtrim(F.col("EVENT_TYPE").cast(StringType())), 1, 12).alias("EVENT_TYPE"),
            F.substring(F.col("DETAILS").cast(StringType()), 1, 160).alias("DETAILS"),
        )
        .filter(F.col("EVENT_TS").isNotNull() & (F.col("EVENT_TS") < cutoff_ts))
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_AUDIT_EVENT_ARCHIVE against Delta Lake tables."""
    archive_days = _resolve_archive_days(config)

    src_df = read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE)
    aged_df = _select_aged_events(src_df, archive_days).cache()
    try:
        candidate_count = aged_df.count()
        rows_written = 0
        rejected_rows = 0

        if candidate_count == 0:
            if not delta_exists(config, TARGET_SCHEMA_NAME, TARGET_TABLE_NAME):
                empty_df = spark.createDataFrame([], TARGET_SCHEMA)
                write_delta(
                    empty_df,
                    config,
                    TARGET_SCHEMA_NAME,
                    TARGET_TABLE_NAME,
                    mode="overwrite",
                )
        else:
            start_val = allocate_sequence_start(
                config,
                SEQ_NAME,
                count=candidate_count,
                start_value=SEQ_START_VALUE,
                increment=SEQ_INCREMENT,
            )
            max_val = start_val + (candidate_count - 1) * SEQ_INCREMENT
            if max_val > SEQ_END_VALUE:
                raise OverflowError(
                    f"Sequence Transformation [SEQ_AUDIT_ARCHIVE]: Current value [{max_val}] exceeds end value [{SEQ_END_VALUE}]"
                )

            order_win = Window.orderBy(F.col("EVENT_ID").asc_nulls_last())
            staged_df = aged_df.select(
                (F.lit(start_val) + (F.row_number().over(order_win) - F.lit(1)) * F.lit(SEQ_INCREMENT))
                .cast(LongType())
                .alias("ARCHIVE_ID"),
                F.col("ACTOR_USER_ID"),
                F.col("DOCUMENT_ID"),
                F.col("EVENT_TS"),
                F.col("EVENT_TYPE"),
                F.col("DETAILS"),
            )

            if not delta_exists(config, TARGET_SCHEMA_NAME, TARGET_TABLE_NAME):
                rows_written = write_delta(
                    staged_df,
                    config,
                    TARGET_SCHEMA_NAME,
                    TARGET_TABLE_NAME,
                    mode="overwrite",
                )
            else:
                existing_keys = read_delta(
                    spark, config, TARGET_SCHEMA_NAME, TARGET_TABLE_NAME
                ).select(F.col("ARCHIVE_ID").alias("_EXISTING_ARCHIVE_ID"))
                joined = staged_df.join(
                    existing_keys,
                    staged_df["ARCHIVE_ID"] == existing_keys["_EXISTING_ARCHIVE_ID"],
                    how="left",
                ).cache()
                try:
                    reject_df = joined.filter(
                        F.col("ARCHIVE_ID").isNull() | F.col("_EXISTING_ARCHIVE_ID").isNotNull()
                    ).select(*TARGET_COLUMNS)
                    insert_df = joined.filter(
                        F.col("ARCHIVE_ID").isNotNull() & F.col("_EXISTING_ARCHIVE_ID").isNull()
                    ).select(*TARGET_COLUMNS)

                    rejected_rows = reject_df.count()
                    if rejected_rows > 0:
                        write_rejects(reject_df, config, REJECT_NAME)

                    insert_count = insert_df.count()
                    if insert_count > 0:
                        write_delta(
                            insert_df,
                            config,
                            TARGET_SCHEMA_NAME,
                            TARGET_TABLE_NAME,
                            mode="append",
                            overwrite_schema=False,
                        )
                    rows_written = insert_count
                finally:
                    joined.unpersist()
    finally:
        aged_df.unpersist()

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA_NAME}.{TARGET_TABLE_NAME}",
        "archive_days": archive_days,
        "rows_written": rows_written,
        "rejected_rows": rejected_rows,
    }


def main() -> None:
    params: dict[str, str] = {}
    for env_key in ("ARCHIVE_DAYS", "$$ARCHIVE_DAYS"):
        if env_key in os.environ:
            params["$$ARCHIVE_DAYS"] = os.environ[env_key]
    config = PipelineConfig(
        delta_root=os.environ.get("DATABRICKS_DELTA_ROOT", PipelineConfig().delta_root),
        landing_dir=os.environ.get("LANDING_DIR", PipelineConfig().landing_dir),
        load_date=os.environ.get("LOAD_DATE", PipelineConfig().load_date),
        params=params,
    )
    spark = get_spark(app_name=MAPPING_NAME)
    try:
        metrics = run(spark, config)
        print(json.dumps(metrics, indent=2, sort_keys=True))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
