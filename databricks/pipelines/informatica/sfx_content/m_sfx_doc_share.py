"""Databricks PySpark + Delta Lake conversion of Informatica mapping m_SFX_DOC_SHARE.

Folder: SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session: s_m_SFX_DOC_SHARE (enabled)
Source: FF_DOC_SHARE ($PMSourceFileDir/documents/DOC_SHARE/$$LOAD_DATE.psv, pipe-delimited, no header)
Lookup: LKP_ROLE_GRANT (SFX_USERS.ROLE_GRANT, USER_ID = IN_USER_ID, Use First Value)
Target: SFX_DOCUMENTS.DOC_SHARE (PK: SHARE_ID, Treat source rows as=Update, Update else Insert, no truncate)
"""

from __future__ import annotations

import os
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    merge_delta,
    read_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_DOC_SHARE"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_DOC_SHARE"
SESSION_DISABLED = False
TARGET_SCHEMA = "sfx_documents"
TARGET_TABLE = "doc_share"
LOOKUP_SCHEMA = "sfx_users"
LOOKUP_TABLE = "role_grant"
REJECT_NAME = "doc_share1.bad"

FF_DOC_SHARE_SCHEMA = StructType([
    StructField("SHARE_ID", StringType(), True),
    StructField("DOCUMENT_ID", StringType(), True),
    StructField("USER_ID", StringType(), True),
    StructField("ACCESS_LEVEL", StringType(), True),
    StructField("SHARED_DT", StringType(), True),
])


def _read_ff_doc_share(spark: SparkSession, config: PipelineConfig, load_date: str) -> DataFrame:
    file_path = Path(config.landing_dir) / "documents" / "DOC_SHARE" / f"{load_date}.psv"
    return (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "")
        .option("nullValue", "")
        .schema(FF_DOC_SHARE_SCHEMA)
        .csv(str(file_path))
    )


def _prepare_role_grant_lookup(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Build LKP_ROLE_GRANT cache with PowerCenter 'Use First Value' multiple-match policy."""
    lkp_raw = read_delta(spark, config, LOOKUP_SCHEMA, LOOKUP_TABLE)
    order_col = F.col("GRANT_ID").asc_nulls_last() if "GRANT_ID" in lkp_raw.columns else F.monotonically_increasing_id()
    win = Window.partitionBy("USER_ID").orderBy(order_col)
    return (
        lkp_raw
        .filter(F.col("USER_ID").isNotNull())
        .withColumn("_lkp_rn", F.row_number().over(win))
        .filter(F.col("_lkp_rn") == 1)
        .select(
            F.col("USER_ID").cast(LongType()).alias("_LKP_USER_ID"),
            F.rtrim(F.col("ROLE_CD")).alias("lkp_ROLE_CD"),
        )
    )


def transform(raw_df: DataFrame, role_grant_lkp: DataFrame) -> DataFrame:
    """Apply SQ_FF_DOC_SHARE -> EXP_DOC_SHARE -> LKP_ROLE_GRANT -> EXP_ACCESS_LEVEL."""
    exp_doc_share = raw_df.select(
        F.trim(F.col("SHARE_ID")).cast(LongType()).alias("o_SHARE_ID"),
        F.trim(F.col("DOCUMENT_ID")).cast(LongType()).alias("o_DOCUMENT_ID"),
        F.trim(F.col("USER_ID")).cast(LongType()).alias("o_USER_ID"),
        F.upper(F.trim(F.col("ACCESS_LEVEL"))).alias("o_ACCESS_LEVEL"),
        F.to_date(F.trim(F.col("SHARED_DT")), "yyyy-MM-dd").cast(DateType()).alias("o_SHARED_DT"),
    )

    joined = exp_doc_share.join(
        role_grant_lkp,
        exp_doc_share["o_USER_ID"] == role_grant_lkp["_LKP_USER_ID"],
        how="left",
    )

    # PowerCenter DECODE(TRUE, lkp_ROLE_CD = 'ADMIN', 'OWNER',
    #                    lkp_ROLE_CD = 'EDITOR' AND ACCESS_LEVEL = 'VIEW', 'EDIT', ACCESS_LEVEL)
    # NULL comparisons evaluate to FALSE in Spark F.when(), matching PowerCenter semantics.
    effective_access = (
        F.when(F.col("lkp_ROLE_CD") == F.lit("ADMIN"), F.lit("OWNER"))
        .when(
            (F.col("lkp_ROLE_CD") == F.lit("EDITOR")) & (F.col("o_ACCESS_LEVEL") == F.lit("VIEW")),
            F.lit("EDIT"),
        )
        .otherwise(F.col("o_ACCESS_LEVEL"))
    )

    return joined.select(
        F.col("o_SHARE_ID").cast(LongType()).alias("SHARE_ID"),
        F.col("o_DOCUMENT_ID").cast(LongType()).alias("DOCUMENT_ID"),
        F.col("o_USER_ID").cast(LongType()).alias("USER_ID"),
        effective_access.cast(StringType()).alias("ACCESS_LEVEL"),
        F.col("o_SHARED_DT").cast(DateType()).alias("SHARED_DT"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    load_date = config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date
    raw_df = _read_ff_doc_share(spark, config, load_date)
    role_grant_lkp = _prepare_role_grant_lookup(spark, config)
    transformed = transform(raw_df, role_grant_lkp)

    rejects = transformed.filter(F.col("SHARE_ID").isNull())
    rejected_rows = rejects.count()
    if rejected_rows > 0:
        write_rejects(rejects, config, REJECT_NAME)

    valid = transformed.filter(F.col("SHARE_ID").isNotNull())
    # If duplicate SHARE_IDs appear in the same batch, last row wins (sequential Update else Insert).
    dedup_win = Window.partitionBy("SHARE_ID").orderBy(F.monotonically_increasing_id().desc())
    valid_dedup = (
        valid.withColumn("_rn", F.row_number().over(dedup_win))
        .filter(F.col("_rn") == 1)
        .drop("_rn")
    )

    rows_written = valid_dedup.count()
    merge_delta(
        spark,
        valid_dedup,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        key_cols=["SHARE_ID"],
    )

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "load_date": load_date,
        "rows_written": rows_written,
        "rejected_rows": rejected_rows,
    }


if __name__ == "__main__":
    cfg = PipelineConfig(
        delta_root=os.environ.get("DATABRICKS_DELTA_ROOT", PipelineConfig().delta_root),
        landing_dir=os.environ.get("LANDING_DIR", PipelineConfig().landing_dir),
        load_date=os.environ.get("LOAD_DATE", "20261109"),
    )
    session = get_spark(MAPPING_NAME)
    try:
        metrics = run(session, cfg)
        print(metrics)
    finally:
        session.stop()
