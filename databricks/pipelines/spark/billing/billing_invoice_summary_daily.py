"""Databricks PySpark + Delta Lake pipeline converted from legacy Spark job billing_invoice_summary_daily."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "billing_invoice_summary_daily"
DOMAIN = "billing"
TARGET_SCHEMA = "sfx_spark_billing"
TARGET_TABLE = "billing_invoice_summary_daily"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "INVOICE_HDR", "INVOICE_LINE")
    result = spark.sql(
        """
        SELECT h.CUSTOMER_ID, h.INVOICE_DATE, COUNT(*) LINE_COUNT, SUM(l.AMOUNT) AMOUNT
        FROM INVOICE_HDR h JOIN INVOICE_LINE l ON h.INVOICE_ID = l.INVOICE_ID
        GROUP BY h.CUSTOMER_ID, h.INVOICE_DATE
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
