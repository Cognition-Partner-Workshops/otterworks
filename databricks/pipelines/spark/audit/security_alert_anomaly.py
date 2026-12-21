"""Databricks PySpark + Delta Lake pipeline for security_alert_anomaly."""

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

JOB_NAME = "security_alert_anomaly"
DOMAIN = "audit"
TARGET_SCHEMA = "sfx_spark_audit"
TARGET_TABLE = "security_alert_anomaly"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    alerts = read_spark_landing(spark, config, "SECURITY_ALERT").select(
        F.col("SECURITY_ALERT_ID").cast("long").alias("ALERT_ID"),
        F.col("USER_ID").cast("long").alias("USER_ID"),
        F.col("SCORE").cast("double").alias("SCORE"),
    )
    stats = alerts.agg(
        F.avg("SCORE").alias("mean"),
        F.stddev_pop("SCORE").alias("stddev"),
    ).first()
    mean = float(stats["mean"]) if stats is not None and stats["mean"] is not None else 0.0
    stddev = float(stats["stddev"]) if stats is not None and stats["stddev"] not in (None, 0.0) else 1.0

    result = alerts.select(
        "ALERT_ID",
        "USER_ID",
        "SCORE",
        ((F.col("SCORE") - F.lit(mean)) / F.lit(stddev)).cast("double").alias("Z_SCORE"),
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
