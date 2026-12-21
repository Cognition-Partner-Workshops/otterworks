"""Databricks PySpark + Delta Lake pipeline for collab_session_sessionize."""

from __future__ import annotations

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, lag, lit, max as spark_max, min as spark_min, sum as spark_sum, when
from pyspark.sql.window import Window

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    read_spark_landing,
    write_delta,
)

JOB_NAME = "collab_session_sessionize"
DOMAIN = "documents"
TARGET_SCHEMA = "sfx_spark_documents"
SESSION_GAP_SECONDS = 1800.0


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    events = read_spark_landing(spark, config, "COLLAB_SESSION")
    order_win = Window.partitionBy("USER_ID", "DOCUMENT_ID").orderBy("EVENT_AT")
    cum_win = order_win.rowsBetween(Window.unboundedPreceding, Window.currentRow)

    result = (
        events.withColumn("_PREV_AT", lag("EVENT_AT").over(order_win))
        .withColumn(
            "_IS_NEW",
            when(
                col("_PREV_AT").isNull()
                | ((col("EVENT_AT").cast("double") - col("_PREV_AT").cast("double")) > SESSION_GAP_SECONDS),
                lit(1),
            ).otherwise(lit(0)),
        )
        .withColumn("SESSION_NUMBER", spark_sum("_IS_NEW").over(cum_win).cast("long"))
        .groupBy("USER_ID", "DOCUMENT_ID", "SESSION_NUMBER")
        .agg(
            spark_min("EVENT_AT").alias("START_AT"),
            spark_max("EVENT_AT").alias("END_AT"),
        )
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
