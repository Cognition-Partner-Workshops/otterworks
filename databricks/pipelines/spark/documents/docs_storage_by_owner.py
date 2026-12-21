"""Databricks PySpark + Delta Lake pipeline for legacy Spark job `docs_storage_by_owner`."""

from __future__ import annotations

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "docs_storage_by_owner"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
TARGET_TABLE = "docs_storage_by_owner"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "DOCUMENT", "FILE_OBJECT", "APP_USER")
    result = spark.sql(
        """
        SELECT u.USER_ID, u.EMAIL, COUNT(*) AS FILE_COUNT, SUM(f.SIZE_BYTES) AS SIZE_BYTES
        FROM DOCUMENT d
        JOIN FILE_OBJECT f ON d.DOCUMENT_ID = f.DOCUMENT_ID
        JOIN APP_USER u ON d.OWNER_USER_ID = u.USER_ID
        GROUP BY u.USER_ID, u.EMAIL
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
