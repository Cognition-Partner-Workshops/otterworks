"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `docs_search_log_parse`."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import coalesce, col, lit, regexp_extract, when

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "docs_search_log_parse"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
TARGET_TABLE = "docs_search_log_parse"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    extracted = regexp_extract(coalesce(col("RAW_LINE"), lit("")), r"action=(\w+)", 1)
    result = read_spark_landing(spark, config, "SEARCH_INDEX_LOG").withColumn(
        "PARSED_ACTION",
        when(extracted != "", extracted).otherwise(lit(None).cast("string")),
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
