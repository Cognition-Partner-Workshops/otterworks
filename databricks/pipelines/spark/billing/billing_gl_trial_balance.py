"""Databricks PySpark + Delta Lake pipeline converted from legacy Spark job billing_gl_trial_balance."""

from __future__ import annotations

import json

from pyspark.sql import SparkSession

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    register_spark_views,
    write_delta,
)

JOB_NAME = "billing_gl_trial_balance"
DOMAIN = "billing"
TARGET_SCHEMA = "sfx_spark_billing"
TARGET_TABLE = "billing_gl_trial_balance"


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    register_spark_views(spark, config, "GL_ACCOUNT", "GL_JOURNAL_LINE", "CREDIT_NOTE")
    result = spark.sql(
        """
        WITH ledger AS (
            SELECT GL_ACCOUNT_ID, date_format(POSTING_DATE, 'yyyy-MM') PERIOD, CURRENCY_CODE,
                   SUM(DEBIT_AMT) DEBITS, SUM(CREDIT_AMT) CREDITS,
                   SUM(DEBIT_AMT - CREDIT_AMT) NET
            FROM GL_JOURNAL_LINE
            GROUP BY GL_ACCOUNT_ID, date_format(POSTING_DATE, 'yyyy-MM'), CURRENCY_CODE
        ), adjustments AS (
            SELECT GL_ACCOUNT_ID, date_format(POSTING_DATE, 'yyyy-MM') PERIOD, CURRENCY_CODE,
                   SUM(AMOUNT) CREDIT_NOTE_ADJUSTMENTS
            FROM CREDIT_NOTE
            GROUP BY GL_ACCOUNT_ID, date_format(POSTING_DATE, 'yyyy-MM'), CURRENCY_CODE
        ), periods AS (
            SELECT GL_ACCOUNT_ID, PERIOD, CURRENCY_CODE FROM ledger
            UNION
            SELECT GL_ACCOUNT_ID, PERIOD, CURRENCY_CODE FROM adjustments
        )
        SELECT a.GL_ACCOUNT_ID, a.ACCOUNT_CODE, a.ACCOUNT_NAME, a.ACCOUNT_TYPE,
               p.PERIOD, p.CURRENCY_CODE, coalesce(l.DEBITS, 0) DEBITS,
               coalesce(l.CREDITS, 0) CREDITS, coalesce(l.NET, 0) NET,
               coalesce(c.CREDIT_NOTE_ADJUSTMENTS, 0) CREDIT_NOTE_ADJUSTMENTS
        FROM periods p JOIN GL_ACCOUNT a ON p.GL_ACCOUNT_ID = a.GL_ACCOUNT_ID
        LEFT JOIN ledger l ON p.GL_ACCOUNT_ID = l.GL_ACCOUNT_ID
          AND p.PERIOD = l.PERIOD AND p.CURRENCY_CODE = l.CURRENCY_CODE
        LEFT JOIN adjustments c ON p.GL_ACCOUNT_ID = c.GL_ACCOUNT_ID
          AND p.PERIOD = c.PERIOD AND p.CURRENCY_CODE = c.CURRENCY_CODE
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
    spark_session = get_spark(JOB_NAME)
    try:
        print(json.dumps(run(spark_session, PipelineConfig())))
    finally:
        spark_session.stop()
