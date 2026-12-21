"""Databricks PySpark + Delta Lake pipeline for audit_actor_activity_join."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "audit_actor_activity_join"
DOMAIN = "audit"
TARGET_SCHEMA = "sfx_spark_audit"
TARGET_TABLE = "audit_actor_activity_join"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "AUDIT_EVENT", "USER_ACTIVITY_DAILY", "LOGIN_EVENT")
    result = spark.sql(
        """
        WITH activity AS (
            SELECT CASE WHEN LOGIN_COUNT > 12 THEN 0 ELSE USER_ID END USER_KEY,
                   ACTIVITY_DATE, SUM(LOGIN_COUNT) LOGIN_COUNT, SUM(ACTION_COUNT) ACTION_COUNT
            FROM USER_ACTIVITY_DAILY
            GROUP BY CASE WHEN LOGIN_COUNT > 12 THEN 0 ELSE USER_ID END, ACTIVITY_DATE
        ), logins AS (
            SELECT CASE WHEN hour(EVENT_AT) < 8 THEN 0 ELSE USER_ID END USER_KEY,
                   MAX(USER_AGENT) USER_AGENT,
                   concat_ws('\n', collect_list(RAW_LINE)) LOGIN_TEXT
            FROM LOGIN_EVENT
            GROUP BY CASE WHEN hour(EVENT_AT) < 8 THEN 0 ELSE USER_ID END
        )
        SELECT coalesce(a.ACTOR_USER_ID, 0) USER_KEY, a.AUDIT_EVENT_ID,
               a.EVENT_AT, d.ACTIVITY_DATE, d.ACTION_COUNT, l.USER_AGENT,
               octet_length(l.LOGIN_TEXT) LOGIN_TEXT_BYTES
        FROM AUDIT_EVENT a
        JOIN activity d ON coalesce(a.ACTOR_USER_ID, 0) = d.USER_KEY
        JOIN logins l ON coalesce(a.ACTOR_USER_ID, 0) = l.USER_KEY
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
