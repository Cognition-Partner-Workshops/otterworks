"""Databricks PySpark + Delta Lake pipeline converted from legacy Spark job billing_churn_score."""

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

JOB_NAME = "billing_churn_score"
DOMAIN = "billing"
TARGET_SCHEMA = "sfx_spark_billing"
TARGET_TABLE = "billing_churn_score"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    linear = (
        F.lit(-1.8)
        + F.lit(0.04) * (F.col("CUSTOMER_ID") % F.lit(50)).cast("double")
        + F.when(F.col("STATUS") == F.lit("closed"), F.lit(1.2)).otherwise(F.lit(0.0))
    )
    churn_score = (F.lit(1.0) / (F.lit(1.0) + F.exp(-linear))).cast("double")
    result = read_spark_landing(spark, config, "SUBSCRIPTION").withColumn("CHURN_SCORE", churn_score)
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
