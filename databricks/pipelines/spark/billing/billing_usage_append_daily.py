"""Databricks PySpark + Delta Lake pipeline converted from legacy Spark job billing_usage_append_daily."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "billing_usage_append_daily"
DOMAIN = "billing"
TARGET_SCHEMA = "sfx_spark_billing"
TARGET_TABLE = "billing_usage_append_daily"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "USAGE_DAILY")
    result = spark.sql(
        """
        SELECT * FROM USAGE_DAILY WHERE USAGE_DATE = (SELECT MAX(USAGE_DATE) FROM USAGE_DAILY)
        """
    )
    rows_written = write_delta(result, config, TARGET_SCHEMA, TARGET_TABLE, mode="append")
    return {
        "job": JOB_NAME,
        "domain": DOMAIN,
        "target_schema": TARGET_SCHEMA,
        "target_table": TARGET_TABLE,
        "rows_written": rows_written,
    }


if __name__ == "__main__":
    spark_session = get_spark(JOB_NAME)
    try:
        print(json.dumps(run(spark_session, PipelineConfig())))
    finally:
        spark_session.stop()
