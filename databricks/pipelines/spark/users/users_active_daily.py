"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `users_active_daily`."""

from __future__ import annotations

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "users_active_daily"
DOMAIN = "users"
TARGET_SCHEMA = "sfx_spark_users"
TARGET_TABLE = "users_active_daily"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "USER_ACTIVITY_DAILY")
    result = spark.sql(
        """
        SELECT
            ACTIVITY_DATE,
            COUNT(DISTINCT USER_ID) AS ACTIVE_USERS,
            SUM(LOGIN_COUNT) AS LOGINS,
            SUM(ACTION_COUNT) AS ACTIONS
        FROM USER_ACTIVITY_DAILY
        GROUP BY ACTIVITY_DATE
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
    _spark = get_spark(JOB_NAME)
    try:
        print(run(_spark, PipelineConfig()))
    finally:
        _spark.stop()
