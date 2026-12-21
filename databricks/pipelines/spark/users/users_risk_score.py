"""Databricks PySpark + Delta Lake pipeline for legacy Scala Spark job `users_risk_score`."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "users_risk_score"
DOMAIN = "users"
TARGET_SCHEMA = "sfx_spark_users"
TARGET_TABLE = "users_risk_score"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    users = read_spark_landing(spark, config, "USER_ACTIVITY_DAILY")
    linear = (
        F.lit(-2.1)
        + F.col("LOGIN_COUNT").cast("double") * F.lit(0.0004)
        - F.col("ACTION_COUNT").cast("double") * F.lit(0.0001)
    )
    result = users.withColumn("RISK_SCORE", F.lit(1.0) / (F.lit(1.0) + F.exp(-linear)))
    rows_written = write_delta(result, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
    return {
        "job": JOB_NAME,
        "domain": DOMAIN,
        "target_schema": TARGET_SCHEMA,
        "target_table": TARGET_TABLE,
        "rows_written": rows_written,
    }


if __name__ == "__main__":
    _spark = get_spark(JOB_NAME)
    try:
        print(run(_spark, PipelineConfig()))
    finally:
        _spark.stop()
