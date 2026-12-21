"""Databricks PySpark + Delta Lake pipeline for audit_archive_resort."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "audit_archive_resort"
DOMAIN = "audit"
TARGET_SCHEMA = "sfx_spark_audit"
TARGET_TABLE = "audit_archive_resort"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    archive = read_spark_landing(spark, config, "AUDIT_EVENT_ARCHIVE")
    result = (
        archive
        .repartitionByRange(2, "EVENT_TYPE", "EVENT_AT", "AUDIT_EVENT_ARCHIVE_ID")
        .sortWithinPartitions("EVENT_TYPE", "EVENT_AT", "AUDIT_EVENT_ARCHIVE_ID")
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
