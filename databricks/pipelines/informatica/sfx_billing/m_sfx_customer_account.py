"""PySpark + Delta Lake conversion of Informatica PowerCenter mapping m_SFX_CUSTOMER_ACCOUNT.

Folder:   SFX_BILLING
Workflow: wf_SFX_BILLING_DAILY (worklet wklt_SFX_BILLING_STAGE)
Session:  s_m_SFX_CUSTOMER_ACCOUNT (ISENABLED=YES)
Source:   SFX_BILLING.STG_CUSTOMER_ACCOUNT
Lookup:   SFX_BILLING.CUSTOMER_ACCOUNT (LKP_CUSTOMER_ACCOUNT, Use First Value, static cache)
Target:   SFX_BILLING.CUSTOMER_ACCOUNT (PK: CUSTOMER_ID, Data driven Insert + Update as Update)
"""

from __future__ import annotations

import json
from typing import Any

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    get_spark,
    merge_delta,
    read_delta,
    write_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_CUSTOMER_ACCOUNT"
FOLDER_NAME = "SFX_BILLING"
WORKFLOW_NAME = "wf_SFX_BILLING_DAILY"
SESSION_NAME = "s_m_SFX_CUSTOMER_ACCOUNT"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_billing"
SOURCE_TABLE = "stg_customer_account"
TARGET_SCHEMA = "sfx_billing"
TARGET_TABLE = "customer_account"
REJECT_NAME = "customer_account1.bad"

DD_INSERT = 0
DD_UPDATE = 1
DD_DELETE = 2
DD_REJECT = 3

TARGET_COLUMNS = [
    "CUSTOMER_ID",
    "OWNER_USER_ID",
    "ACCOUNT_NAME",
    "STATUS_CD",
    "CURRENCY_CD",
    "CREATED_DT",
    "ACCOUNT_NUMBER",
    "COUNTRY_CD",
    "REGION_CD",
]

TARGET_SCHEMA_STRUCT = StructType([
    StructField("CUSTOMER_ID", LongType(), False),
    StructField("OWNER_USER_ID", LongType(), True),
    StructField("ACCOUNT_NAME", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CURRENCY_CD", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
    StructField("ACCOUNT_NUMBER", StringType(), True),
    StructField("COUNTRY_CD", StringType(), True),
    StructField("REGION_CD", StringType(), True),
])


def _project_source(df: DataFrame) -> DataFrame:
    """SQ_STG_CUSTOMER_ACCOUNT: project and type-cast all 9 source ports."""
    col_map = {c.upper(): c for c in df.columns}
    return df.select(
        F.col(col_map["CUSTOMER_ID"]).cast(LongType()).alias("CUSTOMER_ID"),
        F.col(col_map["OWNER_USER_ID"]).cast(LongType()).alias("OWNER_USER_ID"),
        F.col(col_map["ACCOUNT_NAME"]).cast(StringType()).alias("ACCOUNT_NAME"),
        F.col(col_map["STATUS_CD"]).cast(StringType()).alias("STATUS_CD"),
        F.col(col_map["CURRENCY_CD"]).cast(StringType()).alias("CURRENCY_CD"),
        F.col(col_map["CREATED_DT"]).cast(DateType()).alias("CREATED_DT"),
        F.col(col_map["ACCOUNT_NUMBER"]).cast(StringType()).alias("ACCOUNT_NUMBER"),
        F.col(col_map["COUNTRY_CD"]).cast(StringType()).alias("COUNTRY_CD"),
        F.col(col_map["REGION_CD"]).cast(StringType()).alias("REGION_CD"),
    )


def _lookup_existing_accounts(
    spark: SparkSession, config: PipelineConfig, sq_df: DataFrame
) -> DataFrame:
    """LKP_CUSTOMER_ACCOUNT: static lookup on SFX_BILLING.CUSTOMER_ACCOUNT (CUSTOMER_ID = IN_CUSTOMER_ID)."""
    if not delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
        return sq_df.withColumn("lkp_CUSTOMER_ID", F.lit(None).cast(LongType()))

    lkp_raw = read_delta(spark, config, TARGET_SCHEMA, TARGET_TABLE)
    lkp_col_map = {c.upper(): c for c in lkp_raw.columns}
    lkp_df = (
        lkp_raw.select(
            F.col(lkp_col_map["CUSTOMER_ID"]).cast(LongType()).alias("lkp_CUSTOMER_ID")
        )
        .filter(F.col("lkp_CUSTOMER_ID").isNotNull())
        .dropDuplicates(["lkp_CUSTOMER_ID"])
    )
    return sq_df.join(
        F.broadcast(lkp_df),
        sq_df["CUSTOMER_ID"] == lkp_df["lkp_CUSTOMER_ID"],
        how="left",
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_CUSTOMER_ACCOUNT: upsert staging customer accounts into SFX_BILLING.CUSTOMER_ACCOUNT."""
    stg_df = read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE)
    sq_df = _project_source(stg_df).withColumn("_row_seq", F.monotonically_increasing_id())
    rows_read = sq_df.count()

    # LKP_CUSTOMER_ACCOUNT
    joined_df = _lookup_existing_accounts(spark, config, sq_df)

    # UPD_CUSTOMER_ACCOUNT: IIF(ISNULL(lkp_CUSTOMER_ID), DD_INSERT, DD_UPDATE)
    with_strategy = joined_df.withColumn(
        "_row_type",
        F.when(F.col("lkp_CUSTOMER_ID").isNull(), F.lit(DD_INSERT)).otherwise(F.lit(DD_UPDATE)),
    )

    # Primary key CUSTOMER_ID is NOT NULL on target; null keys are rejected by writer
    null_pk_rejects = with_strategy.filter(F.col("CUSTOMER_ID").isNull()).select(*TARGET_COLUMNS)
    valid_df = with_strategy.filter(F.col("CUSTOMER_ID").isNotNull())

    # DD_INSERT stream: first row per CUSTOMER_ID inserts; subsequent duplicates reject on PK violation
    ins_window = Window.partitionBy("CUSTOMER_ID").orderBy(F.col("_row_seq").asc())
    ins_candidates = valid_df.filter(F.col("_row_type") == DD_INSERT).withColumn(
        "_rn", F.row_number().over(ins_window)
    )
    inserts_df = ins_candidates.filter(F.col("_rn") == 1).select(*TARGET_COLUMNS)
    dup_ins_rejects = ins_candidates.filter(F.col("_rn") > 1).select(*TARGET_COLUMNS)

    # DD_UPDATE stream: Update as Update (last update wins if multiple staging rows share a PK)
    upd_window = Window.partitionBy("CUSTOMER_ID").orderBy(F.col("_row_seq").desc())
    updates_df = (
        valid_df.filter(F.col("_row_type") == DD_UPDATE)
        .withColumn("_rn", F.row_number().over(upd_window))
        .filter(F.col("_rn") == 1)
        .select(*TARGET_COLUMNS)
    )

    rejects_df = null_pk_rejects.unionByName(dup_ins_rejects)
    rejected_rows = rejects_df.count()
    if rejected_rows > 0:
        write_rejects(rejects_df, config, REJECT_NAME, mode="overwrite")

    rows_inserted = inserts_df.count()
    rows_updated = updates_df.count()

    if rows_inserted > 0:
        merge_delta(
            spark,
            inserts_df,
            config,
            TARGET_SCHEMA,
            TARGET_TABLE,
            key_cols=["CUSTOMER_ID"],
            insert_only=True,
        )
    elif not delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
        write_delta(
            spark.createDataFrame([], TARGET_SCHEMA_STRUCT),
            config,
            TARGET_SCHEMA,
            TARGET_TABLE,
            mode="overwrite",
        )

    if rows_updated > 0:
        merge_delta(
            spark,
            updates_df,
            config,
            TARGET_SCHEMA,
            TARGET_TABLE,
            key_cols=["CUSTOMER_ID"],
            update_only=True,
        )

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
    _spark = get_spark(f"otterworks-{MAPPING_NAME.lower()}")
    try:
        _metrics = run(_spark, PipelineConfig())
        print(json.dumps(_metrics, indent=2))
    finally:
        _spark.stop()
