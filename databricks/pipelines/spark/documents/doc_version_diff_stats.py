"""Databricks PySpark + Delta Lake pipeline for doc_version_diff_stats."""

from __future__ import annotations

import difflib

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, lag, udf
from pyspark.sql.types import DoubleType
from pyspark.sql.window import Window

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "doc_version_diff_stats"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"


@udf(DoubleType())
def similarity(before: str | None, after: str | None) -> float:
    return difflib.SequenceMatcher(None, before or "", after or "").ratio()


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    versions = read_spark_landing(spark, config, "DOC_VERSION")
    previous = lag("BODY").over(Window.partitionBy("DOCUMENT_ID").orderBy("VERSION_NUMBER"))
    result = (
        versions.withColumn("PREVIOUS_BODY", previous)
        .withColumn("SIMILARITY", similarity(col("PREVIOUS_BODY"), col("BODY")))
    )
    rows_written = write_delta(result, config, TARGET_SCHEMA, JOB_NAME, mode="overwrite")
    return {
        "job": JOB_NAME,
        "domain": DOMAIN,
        "target_schema": TARGET_SCHEMA,
        "target_table": JOB_NAME,
        "rows_written": rows_written,
    }


if __name__ == "__main__":
    session = get_spark(JOB_NAME)
    try:
        print(run(session, PipelineConfig()))
    finally:
        session.stop()
