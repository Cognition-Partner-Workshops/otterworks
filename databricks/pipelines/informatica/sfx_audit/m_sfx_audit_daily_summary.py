"""PySpark + Delta Lake conversion of Informatica mapping m_SFX_AUDIT_DAILY_SUMMARY.

Folder:   SFX_AUDIT
Workflow: wf_SFX_AUDIT_DAILY
Session:  s_m_SFX_AUDIT_DAILY_SUMMARY (ISENABLED=YES)

Pipeline lineage:
  SFX_AUDIT.AUDIT_EVENT (SQ_AUDIT_EVENT)
    -> EXP_SUMMARY_KEYS (o_SUMMARY_DT = TRUNC(EVENT_TS, 'DD'), o_IS_EXPORT = IIF(EVENT_TYPE = 'DOC_EXPORT', 1, 0))
    -> AGG_DAILY_EVENTS (GROUP BY SUMMARY_DT, CUSTOMER_ID; EVENT_COUNT = COUNT(o_EVENT_ID), EXPORT_COUNT = SUM(o_IS_EXPORT))
    -> SEQ_AUDIT_SUMMARY (NEXTVAL -> SUMMARY_ID, Current Value = 50001, Increment By = 1, Reset = NO)
    -> SFX_AUDIT.AUDIT_DAILY_SUMMARY (Insert, Truncate = NO)
"""

from __future__ import annotations

import json
import os
from typing import Any

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, IntegerType, LongType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    allocate_sequence_start,
    get_spark,
    read_delta,
    write_delta,
)

MAPPING_NAME = "m_SFX_AUDIT_DAILY_SUMMARY"
FOLDER_NAME = "SFX_AUDIT"
WORKFLOW_NAME = "wf_SFX_AUDIT_DAILY"
SESSION_NAME = "s_m_SFX_AUDIT_DAILY_SUMMARY"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_audit"
SOURCE_TABLE = "audit_event"
TARGET_SCHEMA = "sfx_audit"
TARGET_TABLE = "audit_daily_summary"

SEQ_NAME = "SEQ_AUDIT_SUMMARY"
SEQ_INITIAL_VALUE = 50001
SEQ_INCREMENT = 1

TARGET_SCHEMA_STRUCT = StructType(
    [
        StructField("SUMMARY_ID", LongType(), False),
        StructField("SUMMARY_DT", DateType(), True),
        StructField("CUSTOMER_ID", LongType(), True),
        StructField("EVENT_COUNT", LongType(), True),
        StructField("EXPORT_COUNT", IntegerType(), True),
    ]
)


def transform(audit_event_df: DataFrame) -> DataFrame:
    """Apply SQ_AUDIT_EVENT -> EXP_SUMMARY_KEYS -> AGG_DAILY_EVENTS."""
    # SQ_AUDIT_EVENT: project EVENT_ID, CUSTOMER_ID, EVENT_TS, EVENT_TYPE
    sq_df = audit_event_df.select(
        F.col("EVENT_ID").cast(LongType()).alias("EVENT_ID"),
        F.col("CUSTOMER_ID").cast(LongType()).alias("CUSTOMER_ID"),
        F.col("EVENT_TS"),
        F.rtrim(F.col("EVENT_TYPE")).alias("EVENT_TYPE"),
    )

    # EXP_SUMMARY_KEYS:
    #   o_SUMMARY_DT = TRUNC(EVENT_TS, 'DD')
    #   o_IS_EXPORT  = IIF(EVENT_TYPE = 'DOC_EXPORT', 1, 0)  (NULL condition -> FALSE -> 0)
    exp_df = sq_df.select(
        F.col("EVENT_ID").alias("o_EVENT_ID"),
        F.col("CUSTOMER_ID").alias("o_CUSTOMER_ID"),
        F.to_date(F.col("EVENT_TS")).alias("o_SUMMARY_DT"),
        F.when(F.col("EVENT_TYPE") == F.lit("DOC_EXPORT"), F.lit(1))
        .otherwise(F.lit(0))
        .cast(IntegerType())
        .alias("o_IS_EXPORT"),
    )

    # AGG_DAILY_EVENTS:
    #   GROUP BY SUMMARY_DT, CUSTOMER_ID
    #   EVENT_COUNT  = COUNT(o_EVENT_ID)
    #   EXPORT_COUNT = SUM(o_IS_EXPORT)
    agg_df = (
        exp_df.groupBy(
            F.col("o_SUMMARY_DT").alias("SUMMARY_DT"),
            F.col("o_CUSTOMER_ID").alias("CUSTOMER_ID"),
        )
        .agg(
            F.count(F.col("o_EVENT_ID")).cast(LongType()).alias("EVENT_COUNT"),
            F.sum(F.col("o_IS_EXPORT")).cast(IntegerType()).alias("EXPORT_COUNT"),
        )
    )
    return agg_df


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_AUDIT_DAILY_SUMMARY against Delta Lake tables under config.delta_root."""
    source_df = read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE)
    agg_df = transform(source_df)

    # Materialize deterministic row order for SEQ_AUDIT_SUMMARY allocation
    row_count = agg_df.count()
    seq_start = allocate_sequence_start(
        config,
        SEQ_NAME,
        row_count,
        start_value=SEQ_INITIAL_VALUE,
        increment=SEQ_INCREMENT,
    )

    if row_count == 0:
        out_df = spark.createDataFrame([], TARGET_SCHEMA_STRUCT)
    else:
        order_window = Window.orderBy(
            F.col("SUMMARY_DT").asc_nulls_last(),
            F.col("CUSTOMER_ID").asc_nulls_last(),
        )
        out_df = agg_df.withColumn(
            "SUMMARY_ID",
            (
                F.lit(seq_start)
                + (F.row_number().over(order_window) - F.lit(1)) * F.lit(SEQ_INCREMENT)
            ).cast(LongType()),
        ).select(
            F.col("SUMMARY_ID").cast(LongType()),
            F.col("SUMMARY_DT").cast(DateType()),
            F.col("CUSTOMER_ID").cast(LongType()),
            F.col("EVENT_COUNT").cast(LongType()),
            F.col("EXPORT_COUNT").cast(IntegerType()),
        )

    # Session s_m_SFX_AUDIT_DAILY_SUMMARY: Treat source rows as = Insert, Truncate = NO
    rows_written = write_delta(
        out_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        mode="append",
        overwrite_schema=False,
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
        "sequence_start": seq_start,
    }


def main() -> None:
    config = PipelineConfig(
        delta_root=os.environ.get("DATABRICKS_DELTA_ROOT", PipelineConfig().delta_root),
        landing_dir=os.environ.get("LANDING_DIR", PipelineConfig().landing_dir),
        load_date=os.environ.get("LOAD_DATE", "20261109"),
    )
    spark = get_spark(app_name=MAPPING_NAME)
    try:
        metrics = run(spark, config)
        print(json.dumps(metrics, indent=2))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
