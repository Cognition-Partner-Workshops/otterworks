"""Databricks PySpark + Delta Lake pipeline converted from legacy Spark job billing_revenue_by_plan."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "billing_revenue_by_plan"
DOMAIN = "billing"
TARGET_SCHEMA = "sfx_spark_billing"
TARGET_TABLE = "billing_revenue_by_plan"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "INVOICE_LINE", "PLAN_CATALOG")
    result = spark.sql(
        """
        SELECT p.PLAN_ID, p.PLAN_NAME, SUM(l.AMOUNT) REVENUE
        FROM INVOICE_LINE l JOIN PLAN_CATALOG p ON l.PLAN_ID = p.PLAN_ID
        GROUP BY p.PLAN_ID, p.PLAN_NAME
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
    spark_session = get_spark(JOB_NAME)
    try:
        print(json.dumps(run(spark_session, PipelineConfig())))
    finally:
        spark_session.stop()
