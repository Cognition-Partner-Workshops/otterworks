"""Databricks PySpark + Delta Lake conversion of Informatica mapping m_SFX_DOCUMENT.

Folder:   SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session:  s_m_SFX_DOCUMENT (ISENABLED=YES, Treat source rows as=Data driven,
          Insert=YES, Update as Update=YES, Update else Insert=NO,
          Delete=YES, Truncate target table option=NO)

Pipeline summary:
  STG_DOCUMENT (SFX_DOCUMENTS.STG_DOCUMENT)
    -> SQ_STG_DOCUMENT (Source Qualifier)
    -> EXP_OWNER_CHECK (:LKP.LKP_APP_USER_STATUS(OWNER_USER_ID) against SFX_USERS.APP_USER)
    -> FIL_KNOWN_OWNER (NOT ISNULL(o_OWNER_STATUS))
    -> LKP_DOCUMENT (connected lookup against SFX_DOCUMENTS.DOCUMENT on DOCUMENT_ID)
    -> UPD_DOCUMENT (IIF(ISNULL(lkp_DOCUMENT_ID), DD_INSERT, DD_UPDATE))
    -> DOCUMENT (SFX_DOCUMENTS.DOCUMENT)
"""

from __future__ import annotations

import json
import os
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

MAPPING_NAME = "m_SFX_DOCUMENT"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_DOCUMENT"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_documents"
SOURCE_TABLE = "stg_document"
LOOKUP_USER_SCHEMA = "sfx_users"
LOOKUP_USER_TABLE = "app_user"
TARGET_SCHEMA = "sfx_documents"
TARGET_TABLE = "document"
REJECT_NAME = "document1.bad"

DD_INSERT = 0
DD_UPDATE = 1

TARGET_STRUCT = StructType([
    StructField("DOCUMENT_ID", LongType(), False),
    StructField("FOLDER_ID", LongType(), True),
    StructField("OWNER_USER_ID", LongType(), True),
    StructField("CUSTOMER_ID", LongType(), True),
    StructField("DOCUMENT_NAME", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("FILE_TYPE", StringType(), True),
])

TARGET_COLUMNS = [f.name for f in TARGET_STRUCT.fields]


def _upper_columns(df: DataFrame) -> DataFrame:
    return df.toDF(*[c.upper() for c in df.columns])


def _load_app_user_lookup(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Build LKP_APP_USER_STATUS cache (USER_ID -> STATUS_CD, Use First Value)."""
    if not delta_exists(config, LOOKUP_USER_SCHEMA, LOOKUP_USER_TABLE):
        empty_schema = StructType([
            StructField("_LKP_USER_ID", LongType(), True),
            StructField("o_OWNER_STATUS", StringType(), True),
        ])
        return spark.createDataFrame([], empty_schema)

    raw = _upper_columns(read_delta(spark, config, LOOKUP_USER_SCHEMA, LOOKUP_USER_TABLE))
    w = Window.partitionBy("USER_ID").orderBy(F.monotonically_increasing_id())
    return (
        raw.select(
            F.col("USER_ID").cast(LongType()).alias("USER_ID"),
            F.substring(F.rtrim(F.col("STATUS_CD").cast(StringType())), 1, 12).alias("STATUS_CD"),
        )
        .filter(F.col("USER_ID").isNotNull())
        .withColumn("_rn", F.row_number().over(w))
        .filter(F.col("_rn") == 1)
        .select(
            F.col("USER_ID").alias("_LKP_USER_ID"),
            F.col("STATUS_CD").alias("o_OWNER_STATUS"),
        )
    )


def _load_document_lookup(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Build LKP_DOCUMENT cache (DOCUMENT_ID -> lkp_DOCUMENT_ID, Use First Value)."""
    if not delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
        empty_schema = StructType([
            StructField("_LKP_DOC_KEY", LongType(), True),
            StructField("lkp_DOCUMENT_ID", LongType(), True),
        ])
        return spark.createDataFrame([], empty_schema)

    raw = _upper_columns(read_delta(spark, config, TARGET_SCHEMA, TARGET_TABLE))
    return (
        raw.select(F.col("DOCUMENT_ID").cast(LongType()).alias("_LKP_DOC_KEY"))
        .filter(F.col("_LKP_DOC_KEY").isNotNull())
        .dropDuplicates(["_LKP_DOC_KEY"])
        .withColumn("lkp_DOCUMENT_ID", F.col("_LKP_DOC_KEY"))
    )


def _project_target(df: DataFrame) -> DataFrame:
    """Cast and apply target field precisions (VARCHAR(120), CHAR(12), CHAR(8))."""
    return df.select(
        F.col("DOCUMENT_ID").cast(LongType()).alias("DOCUMENT_ID"),
        F.col("FOLDER_ID").cast(LongType()).alias("FOLDER_ID"),
        F.col("OWNER_USER_ID").cast(LongType()).alias("OWNER_USER_ID"),
        F.col("CUSTOMER_ID").cast(LongType()).alias("CUSTOMER_ID"),
        F.substring(F.col("DOCUMENT_NAME").cast(StringType()), 1, 120).alias("DOCUMENT_NAME"),
        F.col("CREATED_DT").cast(DateType()).alias("CREATED_DT"),
        F.substring(F.rtrim(F.col("STATUS_CD").cast(StringType())), 1, 12).alias("STATUS_CD"),
        F.substring(F.rtrim(F.col("FILE_TYPE").cast(StringType())), 1, 8).alias("FILE_TYPE"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict[str, Any]:
    """Execute m_SFX_DOCUMENT: upsert documents with a known owner into SFX_DOCUMENTS.DOCUMENT."""
    # 1. SQ_STG_DOCUMENT
    sq_df = _upper_columns(read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE)).select(
        F.col("DOCUMENT_ID").cast(LongType()).alias("DOCUMENT_ID"),
        F.col("FOLDER_ID").cast(LongType()).alias("FOLDER_ID"),
        F.col("OWNER_USER_ID").cast(LongType()).alias("OWNER_USER_ID"),
        F.col("CUSTOMER_ID").cast(LongType()).alias("CUSTOMER_ID"),
        F.col("DOCUMENT_NAME").cast(StringType()).alias("DOCUMENT_NAME"),
        F.col("CREATED_DT").cast(DateType()).alias("CREATED_DT"),
        F.col("STATUS_CD").cast(StringType()).alias("STATUS_CD"),
        F.col("FILE_TYPE").cast(StringType()).alias("FILE_TYPE"),
    )
    rows_read = sq_df.count()

    # 2. EXP_OWNER_CHECK (:LKP.LKP_APP_USER_STATUS(OWNER_USER_ID))
    lkp_user_df = _load_app_user_lookup(spark, config)
    exp_df = sq_df.join(
        lkp_user_df,
        sq_df["OWNER_USER_ID"] == lkp_user_df["_LKP_USER_ID"],
        how="left",
    ).drop("_LKP_USER_ID")

    # 3. FIL_KNOWN_OWNER (NOT ISNULL(o_OWNER_STATUS))
    fil_df = exp_df.filter(F.col("o_OWNER_STATUS").isNotNull()).drop("o_OWNER_STATUS")
    rows_after_filter = fil_df.count()

    # 4. LKP_DOCUMENT (DOCUMENT_ID = IN_DOCUMENT_ID)
    lkp_doc_df = _load_document_lookup(spark, config)
    lkp_joined = fil_df.join(
        lkp_doc_df,
        fil_df["DOCUMENT_ID"] == lkp_doc_df["_LKP_DOC_KEY"],
        how="left",
    ).drop("_LKP_DOC_KEY")

    # 5. UPD_DOCUMENT: IIF(ISNULL(lkp_DOCUMENT_ID), DD_INSERT, DD_UPDATE)
    upd_df = (
        lkp_joined.withColumn(
            "_row_type",
            F.when(F.col("lkp_DOCUMENT_ID").isNull(), F.lit(DD_INSERT)).otherwise(F.lit(DD_UPDATE)),
        )
        .drop("lkp_DOCUMENT_ID")
        .withColumn("_seq", F.monotonically_increasing_id())
    )

    # Reject rows violating NOT NULL primary key (DOCUMENT_ID IS NULL)
    null_pk_rejects = _project_target(upd_df.filter(F.col("DOCUMENT_ID").isNull()))
    valid_df = upd_df.filter(F.col("DOCUMENT_ID").isNotNull())

    # Separate DD_INSERT and DD_UPDATE; for duplicate PKs within a single batch:
    # - DD_INSERT keeps the first row and rejects duplicates (PK constraint violation)
    # - DD_UPDATE keeps the last row (sequential updates overwrite earlier values)
    ins_raw = valid_df.filter(F.col("_row_type") == DD_INSERT)
    w_ins = Window.partitionBy("DOCUMENT_ID").orderBy(F.col("_seq").asc())
    ins_ranked = ins_raw.withColumn("_rn", F.row_number().over(w_ins))
    ins_df = _project_target(ins_ranked.filter(F.col("_rn") == 1))
    dup_ins_rejects = _project_target(ins_ranked.filter(F.col("_rn") > 1))

    upd_raw = valid_df.filter(F.col("_row_type") == DD_UPDATE)
    w_upd = Window.partitionBy("DOCUMENT_ID").orderBy(F.col("_seq").desc())
    upd_final_df = _project_target(upd_raw.withColumn("_rn", F.row_number().over(w_upd)).filter(F.col("_rn") == 1))

    rejects_df = null_pk_rejects.unionByName(dup_ins_rejects)
    rejected_rows = rejects_df.count()
    if rejected_rows > 0:
        write_rejects(rejects_df, config, REJECT_NAME, mode="overwrite")

    rows_inserted = ins_df.count()
    rows_updated = upd_final_df.count()

    if not delta_exists(config, TARGET_SCHEMA, TARGET_TABLE):
        if rows_inserted > 0:
            write_delta(ins_df, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
        else:
            empty_target = spark.createDataFrame([], TARGET_STRUCT)
            write_delta(empty_target, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
    else:
        if rows_inserted > 0:
            merge_delta(
                spark,
                ins_df,
                config,
                TARGET_SCHEMA,
                TARGET_TABLE,
                key_cols=["DOCUMENT_ID"],
                insert_only=True,
            )
        if rows_updated > 0:
            merge_delta(
                spark,
                upd_final_df,
                config,
                TARGET_SCHEMA,
                TARGET_TABLE,
                key_cols=["DOCUMENT_ID"],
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
        "rows_filtered_out": rows_read - rows_after_filter,
        "rows_inserted": rows_inserted,
        "rows_updated": rows_updated,
        "rows_written": rows_inserted + rows_updated,
        "rejected_rows": rejected_rows,
    }


def _config_from_env() -> PipelineConfig:
    return PipelineConfig(
        delta_root=os.environ.get("DATABRICKS_DELTA_ROOT", PipelineConfig().delta_root),
        landing_dir=os.environ.get("LANDING_DIR", PipelineConfig().landing_dir),
        load_date=os.environ.get("LOAD_DATE", "20261109"),
    )


if __name__ == "__main__":
    spark_session = get_spark(f"otterworks-{MAPPING_NAME.lower()}")
    try:
        metrics = run(spark_session, _config_from_env())
        print(json.dumps(metrics, indent=2, sort_keys=True))
    finally:
        spark_session.stop()
