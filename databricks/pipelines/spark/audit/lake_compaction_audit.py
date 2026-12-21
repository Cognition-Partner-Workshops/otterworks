"""Databricks PySpark + Delta Lake pipeline for lake_compaction_audit."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    get_spark,
    read_delta,
    write_delta,
)
from databricks.pipelines.spark.audit import audit_daily_summary

JOB_NAME = "lake_compaction_audit"
DOMAIN = "audit"
TARGET_SCHEMA = "sfx_spark_audit"
TARGET_TABLE = "lake_compaction_audit"
UPSTREAM_SCHEMA = "sfx_spark_audit"
UPSTREAM_TABLE = "audit_daily_summary"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    source_schema = config.param("source_schema", UPSTREAM_SCHEMA) or UPSTREAM_SCHEMA
    source_table = config.param("source_table", UPSTREAM_TABLE) or UPSTREAM_TABLE
    num_files = int(config.param("num_files", "2") or "2")

    if not delta_exists(config, source_schema, source_table):
        if source_schema == UPSTREAM_SCHEMA and source_table == UPSTREAM_TABLE:
            audit_daily_summary.run(spark, config)
        else:
            raise FileNotFoundError(
                f"Upstream Delta table not found: {config.table_path(source_schema, source_table)}"
            )

    frame = read_delta(spark, config, source_schema, source_table).coalesce(num_files)
    rows_written = write_delta(frame, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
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
