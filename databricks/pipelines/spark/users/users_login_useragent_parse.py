"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `users_login_useragent_parse`."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "users_login_useragent_parse"
DOMAIN = "users"
TARGET_SCHEMA = "sfx_spark_users"
TARGET_TABLE = "users_login_useragent_parse"

_BROWSER_PATTERN = r"(Chrome|Firefox|Safari)/(\S+)"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    login_events = read_spark_landing(spark, config, "LOGIN_EVENT")
    extracted = F.regexp_extract(F.coalesce(F.col("USER_AGENT"), F.lit("")), _BROWSER_PATTERN, 0)
    result = login_events.withColumn(
        "BROWSER",
        F.when(extracted != "", extracted).otherwise(F.lit("Other")),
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
    _spark = get_spark(JOB_NAME)
    try:
        print(run(_spark, PipelineConfig()))
    finally:
        _spark.stop()
