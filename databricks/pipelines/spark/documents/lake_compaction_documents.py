"""Databricks PySpark + Delta Lake pipeline for legacy Scala Spark job `lake_compaction_documents`."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, pmod

from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    get_spark,
    read_delta,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "lake_compaction_documents"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
TARGET_TABLE = "lake_compaction_documents"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    source_schema = config.param("source_schema", TARGET_SCHEMA) or TARGET_SCHEMA
    source_table = config.param("source_table", "docs_event_export_hourly") or "docs_event_export_hourly"
    if delta_exists(config, source_schema, source_table):
        source = read_delta(spark, config, source_schema, source_table)
    else:
        source = read_spark_landing(spark, config, "DOCUMENT").withColumn(
            "EXPORT_BUCKET",
            pmod(col("DOCUMENT_ID"), col("DOCUMENT_ID") * 0 + 10000),
        )
    rows_written = write_delta(
        source.coalesce(4),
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
