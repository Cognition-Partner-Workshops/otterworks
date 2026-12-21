"""Databricks PySpark + Delta Lake pipeline for legacy Scala Spark job `docs_share_activity`."""

from __future__ import annotations

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "docs_share_activity"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
TARGET_TABLE = "docs_share_activity"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "DOC_SHARE", "DOCUMENT")
    result = spark.sql(
        """
        SELECT d.OWNER_USER_ID, s.PERMISSION, COUNT(*) AS SHARES,
               COUNT(DISTINCT s.SHARED_WITH_USER_ID) AS RECIPIENTS
        FROM DOC_SHARE s
        JOIN DOCUMENT d ON s.DOCUMENT_ID = d.DOCUMENT_ID
        GROUP BY d.OWNER_USER_ID, s.PERMISSION
        """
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
