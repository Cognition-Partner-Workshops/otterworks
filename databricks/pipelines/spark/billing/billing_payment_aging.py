"""Databricks PySpark + Delta Lake pipeline converted from legacy Spark job billing_payment_aging."""

from __future__ import annotations

import json

from pyspark.sql import DataFrame, SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    get_spark,
    read_delta,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "billing_payment_aging"
DOMAIN = "billing"
TARGET_SCHEMA = "sfx_spark_billing"
TARGET_TABLE = "billing_payment_aging"


def _read_billing_source(spark: SparkSession, config: PipelineConfig, table: str) -> DataFrame:
    if delta_exists(config, "sfx_billing", table.lower()):
        return read_delta(spark, config, "sfx_billing", table.lower())
    return read_spark_landing(spark, config, table)


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    _read_billing_source(spark, config, "PAYMENT").createOrReplaceTempView("PAYMENT")
    _read_billing_source(spark, config, "INVOICE_HDR").createOrReplaceTempView("INVOICE_HDR")
    result = spark.sql(
        """
        SELECT h.customer_id, h.invoice_id, datediff(p.payment_date, h.due_date) DAYS_LATE,
               h.total_amount, p.amount PAID_AMOUNT
        FROM INVOICE_HDR h LEFT JOIN PAYMENT p ON h.invoice_id = p.invoice_id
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
