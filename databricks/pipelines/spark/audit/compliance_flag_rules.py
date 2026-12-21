"""Databricks PySpark + Delta Lake pipeline for compliance_flag_rules (ported from ComplianceFlagRules.scala)."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "compliance_flag_rules"
DOMAIN = "audit"
TARGET_SCHEMA = "sfx_spark_audit"
TARGET_TABLE = "compliance_flag_rules"
SEVERITY_THRESHOLD = 7000


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    flags = read_spark_landing(spark, config, "COMPLIANCE_FLAG")
    result = flags.select(
        F.col("COMPLIANCE_FLAG_ID").cast("long").alias("FLAG_ID"),
        F.col("DOCUMENT_ID").cast("long").alias("DOCUMENT_ID"),
        F.col("SEVERITY").cast("int").alias("SEVERITY"),
        F.when(F.col("STATUS") == F.lit("closed"), F.lit("resolved"))
        .when(F.col("SEVERITY") >= F.lit(SEVERITY_THRESHOLD), F.lit("review"))
        .otherwise(F.lit("monitor"))
        .alias("DISPOSITION"),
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
