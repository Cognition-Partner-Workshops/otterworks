"""Databricks PySpark + Delta Lake pipeline for docs_folder_tree_walk."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.types import LongType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "docs_folder_tree_walk"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
MAX_HOPS = 20


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    folders = read_spark_landing(spark, config, "FOLDER")
    parents = folders.rdd.map(lambda r: (r.FOLDER_ID, r.PARENT_FOLDER_ID))
    lookup = spark.sparkContext.broadcast(dict(parents.collect()))

    def walk(row: tuple[int, int | None]) -> tuple[int, int, int]:
        folder_id = row[0]
        cur = folder_id
        depth = 0
        table = lookup.value
        for _ in range(MAX_HOPS):
            parent = table.get(cur)
            if parent is not None:
                depth += 1
            cur = parent or cur
        return (folder_id, cur, depth)

    schema = StructType([
        StructField("FOLDER_ID", LongType(), True),
        StructField("ROOT_FOLDER_ID", LongType(), True),
        StructField("DEPTH", LongType(), True),
    ])
    try:
        result = spark.createDataFrame(parents.map(walk), schema=schema)
        rows_written = write_delta(result, config, TARGET_SCHEMA, JOB_NAME, mode="overwrite")
    finally:
        lookup.unpersist()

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
