"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `docs_tag_normalize`."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import coalesce, col, lit, lower, regexp_replace

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "docs_tag_normalize"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
TARGET_TABLE = "docs_tag_normalize"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    stripped = regexp_replace(lower(coalesce(col("TAG"), lit(""))), r"^\s+|\s+$", "")
    result = read_spark_landing(spark, config, "DOC_TAG").withColumn(
        "NORMALIZED_TAG",
        regexp_replace(stripped, r"\s+", "-"),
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
        print(run(spark, PipelineConfig()))
    finally:
        spark.stop()
