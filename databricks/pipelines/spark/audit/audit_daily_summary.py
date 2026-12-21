"""Databricks PySpark + Delta Lake pipeline for audit_daily_summary (ported from AuditDailySummary.scala)."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "audit_daily_summary"
DOMAIN = "audit"
TARGET_SCHEMA = "sfx_spark_audit"
TARGET_TABLE = "audit_daily_summary"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "AUDIT_EVENT")
    result = spark.sql(
        """
        SELECT to_date(EVENT_AT) AS EVENT_DATE,
               EVENT_TYPE,
               COUNT(*) AS EVENT_COUNT,
               COUNT(DISTINCT ACTOR_USER_ID) AS ACTORS
        FROM AUDIT_EVENT
        GROUP BY to_date(EVENT_AT), EVENT_TYPE
        """
    )
    rows_written = write_delta(result, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
    return {
        "job": JOB_NAME,
        "domain": DOMAIN,
        "target_schema": TARGET_SCHEMA,
        "target_table": TARGET_TABLE,
        "rows_written": rows_written,
    }


if __name__ == "__main__":
    spark = get_spark(JOB_NAME)
    try:
        print(json.dumps(run(spark, PipelineConfig())))
    finally:
        spark.stop()
