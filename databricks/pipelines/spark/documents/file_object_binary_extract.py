"""Databricks PySpark + Delta Lake pipeline for file_object_binary_extract."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, regexp_extract, udf
from pyspark.sql.types import LongType, StringType, StructField, StructType

from databricks.common.binary_documents import extract_document
from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "file_object_binary_extract"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"

EXTRACT_SCHEMA = StructType([
    StructField("MEDIA_TYPE", StringType(), True),
    StructField("TEXT", StringType(), True),
    StructField("PAGE_COUNT", LongType(), True),
    StructField("SHA256", StringType(), True),
    StructField("ERROR", StringType(), True),
])

extract = udf(extract_document, EXTRACT_SCHEMA)


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    blob_glob = f"{config.landing_dir}/documents/FILE_OBJECT_BLOBS/*"
    files = spark.read.format("binaryFile").load(blob_glob)
    extracted = (
        files.select(
            regexp_extract("path", r"(documents/FILE_OBJECT_BLOBS/[^/]+)$", 1).alias("STORAGE_KEY"),
            extract(col("content")).alias("EXTRACT"),
        )
        .select("STORAGE_KEY", "EXTRACT.*")
        .cache()
    )
    try:
        objects = read_spark_landing(spark, config, "FILE_OBJECT")
        result = objects.join(extracted, "STORAGE_KEY")
        rows_written = write_delta(result, config, TARGET_SCHEMA, JOB_NAME, mode="overwrite")
    finally:
        extracted.unpersist()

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
