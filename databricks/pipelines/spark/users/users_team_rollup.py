"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `users_team_rollup`."""

from __future__ import annotations

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "users_team_rollup"
DOMAIN = "users"
TARGET_SCHEMA = "sfx_spark_users"
TARGET_TABLE = "users_team_rollup"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "TEAM", "TEAM_MEMBER", "APP_USER")
    result = spark.sql(
        """
        SELECT
            t.TEAM_ID,
            t.TEAM_NAME,
            COUNT(m.USER_ID) AS MEMBERS
        FROM TEAM t
        LEFT JOIN TEAM_MEMBER m ON t.TEAM_ID = m.TEAM_ID
        LEFT JOIN APP_USER u ON m.USER_ID = u.USER_ID
        GROUP BY t.TEAM_ID, t.TEAM_NAME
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
