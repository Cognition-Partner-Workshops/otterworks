"""Databricks PySpark + Delta Lake pipeline for doc_share_graph_reach."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, lit, min as spark_min
from pyspark.sql.types import LongType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "doc_share_graph_reach"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
MAX_DEPTH = 4
SEED_USER_ID = 1


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    edges = (
        read_spark_landing(spark, config, "DOC_SHARE")
        .select(
            col("OWNER_USER_ID").alias("SRC"),
            col("SHARED_WITH_USER_ID").alias("DST"),
        )
        .distinct()
        .cache()
    )
    schema = StructType([
        StructField("USER_ID", LongType(), True),
        StructField("DISTANCE", LongType(), True),
    ])
    frontier = spark.createDataFrame([(SEED_USER_ID, 0)], schema=schema)
    visited = frontier
    cached_frontiers = []
    try:
        for depth in range(1, MAX_DEPTH + 1):
            v_ids = visited.select(col("USER_ID").alias("_VISITED_USER_ID"))
            next_frontier = (
                frontier.alias("f")
                .join(edges.alias("e"), col("f.USER_ID").eqNullSafe(col("e.SRC")), "inner")
                .select(col("e.DST").alias("USER_ID"), lit(depth).cast("long").alias("DISTANCE"))
                .distinct()
                .alias("nf")
                .join(v_ids.alias("v"), col("nf.USER_ID").eqNullSafe(col("v._VISITED_USER_ID")), "left_anti")
                .cache()
            )
            cached_frontiers.append(next_frontier)
            visited = (
                visited.unionByName(next_frontier)
                .groupBy("USER_ID")
                .agg(spark_min("DISTANCE").alias("DISTANCE"))
            )
            frontier = next_frontier

        rows_written = write_delta(visited, config, TARGET_SCHEMA, JOB_NAME, mode="overwrite")
    finally:
        edges.unpersist()
        for cached in cached_frontiers:
            cached.unpersist()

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
