"""PySpark + Delta Lake port of Informatica mapping ``m_SFX_INVOICE_HDR``.

Folder:   SFX_BILLING
Workflow: wf_SFX_BILLING_DAILY
Session:  s_m_SFX_INVOICE_HDR (enabled, Treat source rows as = Data driven)
Source:   SFX_BILLING.STG_INVOICE_HDR
Lookups:  LKP_CUSTOMER_ACCOUNT (SFX_BILLING.CUSTOMER_ACCOUNT)
          LKP_INVOICE_HDR (SFX_BILLING.INVOICE_HDR)
Router:   RTR_VALIDATE_INVOICE
            - VALID: NOT ISNULL(lkp_CUSTOMER_ID) AND NOT ISNULL(TOTAL_AMOUNT) AND NOT ISNULL(INVOICE_DT)
            - DEFAULT1: rejected via UPD_REJECT_INVOICE (DD_REJECT -> invoice_hdr11.bad)
Target:   SFX_BILLING.INVOICE_HDR (UPD_INVOICE_HDR: IIF(ISNULL(lkp_INVOICE_ID), DD_INSERT, DD_UPDATE))
"""

from __future__ import annotations

import json
from typing import Any

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import (
    DateType,
    DecimalType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    get_spark,
    merge_delta,
    read_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_INVOICE_HDR"
FOLDER_NAME = "SFX_BILLING"
WORKFLOW_NAME = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_INVOICE_HDR"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_billing"
SOURCE_TABLE = "stg_invoice_hdr"
CUSTOMER_LKP_SCHEMA = "sfx_billing"
CUSTOMER_LKP_TABLE = "customer_account"
TARGET_SCHEMA = "sfx_billing"
TARGET_TABLE = "invoice_hdr"
REJECT_NAME = "invoice_hdr11"

KEY_COLUMNS = ("INVOICE_ID",)

TARGET_SCHEMA_STRUCT = StructType(
    [
        StructField("INVOICE_ID", LongType(), False),
        StructField("CUSTOMER_ID", LongType(), True),
        StructField("SUBSCRIPTION_ID", LongType(), True),
        StructField("INVOICE_DT", DateType(), True),
        StructField("BILL_DT", DateType(), True),
        StructField("PERIOD_START_DT", DateType(), True),
        StructField("CURRENCY_CD", StringType(), True),
        StructField("TOTAL_AMOUNT", DecimalType(14, 2), True),
        StructField("INVOICE_NUMBER", StringType(), True),
        StructField("TAX_RATE_ID", LongType(), True),
        StructField("SUBTOTAL_AMOUNT", DecimalType(14, 2), True),
        StructField("TAX_AMOUNT", DecimalType(14, 2), True),
        StructField("INVOICE_PERIOD", StringType(), True),
        StructField("PERIOD_KEY", IntegerType(), True),
        StructField("PRIOR_PERIOD_END_DT", DateType(), True),
        StructField("INVOICE_MONTH", IntegerType(), True),
        StructField("PERIOD_CLOSED_CD", StringType(), True),
        StructField("CURRENCY_CONTROL_TOTAL", DecimalType(14, 2), True),
    ]
)

TARGET_COLUMNS = tuple(field.name for field in TARGET_SCHEMA_STRUCT.fields)
NON_KEY_COLUMNS = tuple(c for c in TARGET_COLUMNS if c not in KEY_COLUMNS)


def _normalize_columns(df: DataFrame) -> DataFrame:
    """Uppercase all column names so staging tables seeded in any case match Informatica ports."""
    return df.toDF(*[c.upper() for c in df.columns])


def _project_target(df: DataFrame) -> DataFrame:
    """Shape DataFrame columns to exact SFX_BILLING.INVOICE_HDR types and string lengths."""
    return df.select(
        F.col("INVOICE_ID").cast(LongType()).alias("INVOICE_ID"),
        F.col("CUSTOMER_ID").cast(LongType()).alias("CUSTOMER_ID"),
        F.col("SUBSCRIPTION_ID").cast(LongType()).alias("SUBSCRIPTION_ID"),
        F.col("INVOICE_DT").cast(DateType()).alias("INVOICE_DT"),
        F.col("BILL_DT").cast(DateType()).alias("BILL_DT"),
        F.col("PERIOD_START_DT").cast(DateType()).alias("PERIOD_START_DT"),
        F.substring(F.rtrim(F.col("CURRENCY_CD").cast(StringType())), 1, 3).alias("CURRENCY_CD"),
        F.col("TOTAL_AMOUNT").cast(DecimalType(14, 2)).alias("TOTAL_AMOUNT"),
        F.substring(F.col("INVOICE_NUMBER").cast(StringType()), 1, 32).alias("INVOICE_NUMBER"),
        F.col("TAX_RATE_ID").cast(LongType()).alias("TAX_RATE_ID"),
        F.col("SUBTOTAL_AMOUNT").cast(DecimalType(14, 2)).alias("SUBTOTAL_AMOUNT"),
        F.col("TAX_AMOUNT").cast(DecimalType(14, 2)).alias("TAX_AMOUNT"),
        F.substring(F.rtrim(F.col("INVOICE_PERIOD").cast(StringType())), 1, 7).alias("INVOICE_PERIOD"),
        F.col("PERIOD_KEY").cast(IntegerType()).alias("PERIOD_KEY"),
        F.col("PRIOR_PERIOD_END_DT").cast(DateType()).alias("PRIOR_PERIOD_END_DT"),
        F.col("INVOICE_MONTH").cast(IntegerType()).alias("INVOICE_MONTH"),
        F.substring(F.rtrim(F.col("PERIOD_CLOSED_CD").cast(StringType())), 1, 1).alias("PERIOD_CLOSED_CD"),
        F.col("CURRENCY_CONTROL_TOTAL").cast(DecimalType(14, 2)).alias("CURRENCY_CONTROL_TOTAL"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute mapping ``m_SFX_INVOICE_HDR`` against Delta Lake tables under ``config``."""
    # SQ_STG_INVOICE_HDR
    src_df = _normalize_columns(read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE))
    rows_read = src_df.count()

    # LKP_CUSTOMER_ACCOUNT (Use First Value on CUSTOMER_ID = IN_CUSTOMER_ID)
    if delta_exists(config, CUSTOMER_LKP_SCHEMA, CUSTOMER_LKP_TABLE):
        lkp_cust_df = (
            _normalize_columns(read_delta(spark, config, CUSTOMER_LKP_SCHEMA, CUSTOMER_LKP_TABLE))
            .select(F.col("CUSTOMER_ID").cast(LongType()).alias("lkp_CUSTOMER_ID"))
            .where(F.col("lkp_CUSTOMER_ID").isNotNull())
            .dropDuplicates(["lkp_CUSTOMER_ID"])
        )
    else:
        lkp_cust_df = spark.createDataFrame(
            [], StructType([StructField("lkp_CUSTOMER_ID", LongType(), True)])
        )

    # LKP_INVOICE_HDR (Use First Value on INVOICE_ID = IN_INVOICE_ID)
    if delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
        lkp_inv_df = (
            _normalize_columns(read_delta(spark, config, TARGET_SCHEMA, TARGET_TABLE))
            .select(F.col("INVOICE_ID").cast(LongType()).alias("lkp_INVOICE_ID"))
            .where(F.col("lkp_INVOICE_ID").isNotNull())
            .dropDuplicates(["lkp_INVOICE_ID"])
        )
    else:
        lkp_inv_df = spark.createDataFrame(
            [], StructType([StructField("lkp_INVOICE_ID", LongType(), True)])
        )

    # Connected lookups via left joins (PowerCenter NULL != NULL semantics)
    enriched_df = (
        src_df.alias("sq")
        .join(
            lkp_cust_df.alias("lkp_c"),
            F.col("sq.CUSTOMER_ID").cast(LongType()) == F.col("lkp_c.lkp_CUSTOMER_ID"),
            how="left",
        )
        .join(
            lkp_inv_df.alias("lkp_i"),
            F.col("sq.INVOICE_ID").cast(LongType()) == F.col("lkp_i.lkp_INVOICE_ID"),
            how="left",
        )
    )

    # RTR_VALIDATE_INVOICE:
    # VALID: NOT ISNULL(lkp_CUSTOMER_ID) AND NOT ISNULL(TOTAL_AMOUNT) AND NOT ISNULL(INVOICE_DT)
    # Also reject NULL primary key INVOICE_ID since target INVOICE_HDR.INVOICE_ID is NOT NULL PK.
    valid_cond = (
        F.col("lkp_CUSTOMER_ID").isNotNull()
        & F.col("sq.TOTAL_AMOUNT").isNotNull()
        & F.col("sq.INVOICE_DT").isNotNull()
        & F.col("sq.INVOICE_ID").isNotNull()
    )

    valid_enriched = enriched_df.filter(valid_cond)
    rejected_enriched = enriched_df.filter(~valid_cond)

    # UPD_INVOICE_HDR: IIF(ISNULL(lkp_INVOICE_ID), DD_INSERT, DD_UPDATE)
    rows_inserted = valid_enriched.filter(F.col("lkp_INVOICE_ID").isNull()).count()
    rows_updated = valid_enriched.filter(F.col("lkp_INVOICE_ID").isNotNull()).count()

    valid_target_df = _project_target(valid_enriched.select("sq.*"))
    merge_delta(
        spark,
        valid_target_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        key_cols=KEY_COLUMNS,
        update_cols=NON_KEY_COLUMNS,
    )

    # UPD_REJECT_INVOICE: DD_REJECT -> INVOICE_HDR1 (invoice_hdr11.bad)
    rejected_target_df = _project_target(rejected_enriched.select("sq.*"))
    rejected_rows = write_rejects(rejected_target_df, config, REJECT_NAME, mode="overwrite")

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_read": rows_read,
        "rows_inserted": rows_inserted,
        "rows_updated": rows_updated,
        "rows_written": rows_inserted + rows_updated,
        "rejected_rows": rejected_rows,
    }


if __name__ == "__main__":
    spark_session = get_spark(f"otterworks-{MAPPING_NAME.lower()}")
    try:
        cfg = PipelineConfig()
        metrics = run(spark_session, cfg)
        print(json.dumps(metrics, indent=2))
    finally:
        spark_session.stop()
