"""Databricks PySpark + Delta Lake pipeline for legacy Scala Spark job `team_graph_components`."""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "team_graph_components"
DOMAIN = "users"
TARGET_SCHEMA = "sfx_spark_users"
TARGET_TABLE = "team_graph_components"


def compute_components(teams_df: DataFrame, members_df: DataFrame) -> DataFrame:
    teams = teams_df.select(F.col("TEAM_ID").cast("bigint")).where(F.col("TEAM_ID").isNotNull())
    members = members_df.select(
        F.col("TEAM_ID").cast("bigint"),
        F.col("USER_ID").cast("bigint"),
    ).where(F.col("TEAM_ID").isNotNull() & F.col("USER_ID").isNotNull())

    nodes = teams.union(members.select("TEAM_ID")).distinct()
    edges = (
        members.alias("a")
        .join(members.alias("b"), F.col("a.USER_ID") == F.col("b.USER_ID"))
        .where(F.col("a.TEAM_ID") != F.col("b.TEAM_ID"))
        .select(F.col("a.TEAM_ID").alias("SRC"), F.col("b.TEAM_ID").alias("DST"))
        .distinct()
        .cache()
    )

    labels = nodes.select(
        F.col("TEAM_ID"),
        F.col("TEAM_ID").alias("COMPONENT_ID"),
    ).localCheckpoint(eager=True)

    while True:
        propagated = edges.join(labels, edges.SRC == labels.TEAM_ID).select(
            edges.DST.alias("TEAM_ID"),
            labels.COMPONENT_ID,
        )
        next_labels = (
            labels.unionByName(propagated)
            .groupBy("TEAM_ID")
            .agg(F.min("COMPONENT_ID").alias("COMPONENT_ID"))
            .localCheckpoint(eager=True)
        )
        changed = (
            labels.alias("before")
            .join(next_labels.alias("after"), "TEAM_ID")
            .where(F.col("before.COMPONENT_ID") != F.col("after.COMPONENT_ID"))
            .limit(1)
            .count()
            > 0
        )
        labels.unpersist()
        labels = next_labels
        if not changed:
            break

    edges.unpersist()
    return labels


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    teams_df = read_spark_landing(spark, config, "TEAM")
    members_df = read_spark_landing(spark, config, "TEAM_MEMBER")
    result = compute_components(teams_df, members_df)
    rows_written = write_delta(result, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
    result.unpersist()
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
