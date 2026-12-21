"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `user_pref_json_flatten`."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "user_pref_json_flatten"
DOMAIN = "users"
TARGET_SCHEMA = "sfx_spark_users"
TARGET_TABLE = "user_pref_json_flatten"

PREFERENCE_KEYS = ("theme", "notifications", "locale")


@F.udf(StringType())
def _preference(raw: str | None, key: str) -> str | None:
    try:
        return str(json.loads(raw or "{}").get(key, ""))
    except (ValueError, TypeError):
        return None


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    result = read_spark_landing(spark, config, "USER_PREF")
    for key in PREFERENCE_KEYS:
        result = result.withColumn(key.upper(), _preference(F.col("PREF_JSON"), F.lit(key)))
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
