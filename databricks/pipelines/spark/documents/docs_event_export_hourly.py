"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `docs_event_export_hourly`."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, pmod

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "docs_event_export_hourly"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
TARGET_TABLE = "docs_event_export_hourly"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    events = read_spark_landing(spark, config, "DOCUMENT").withColumn(
        "EXPORT_BUCKET",
        pmod(col("DOCUMENT_ID"), col("DOCUMENT_ID") * 0 + 10000),
    )
    rows_written = write_delta(
        events.repartition(8, "EXPORT_BUCKET"),
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        mode="overwrite",
    )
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
        print(run(spark, PipelineConfig()))
    finally:
        spark.stop()
