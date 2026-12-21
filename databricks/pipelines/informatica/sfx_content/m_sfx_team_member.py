"""PySpark + Delta Lake conversion of Informatica PowerCenter mapping `m_SFX_TEAM_MEMBER`.

Repository provenance:
- Folder:   SFX_CONTENT
- Workflow: wf_SFX_CONTENT_DAILY
- Session:  s_m_SFX_TEAM_MEMBER (ISENABLED="NO" in wf_SFX_CONTENT_DAILY.XML)
- Mapping:  m_SFX_TEAM_MEMBER
- Source:   FF_TEAM_MEMBER ($PMSourceFileDir/users/TEAM_MEMBER/$$LOAD_DATE.psv, pipe-delimited, no header)
- Target:   SFX_USERS.TEAM_MEMBER (Update else Insert on TEAM_MEMBER_ID, Truncate=NO)
"""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType

from databricks.common.runtime import (
    PipelineConfig,
    get_spark,
    merge_delta,
    write_rejects,
)

MAPPING_NAME = "m_SFX_TEAM_MEMBER"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_TEAM_MEMBER"
# s_m_SFX_TEAM_MEMBER has ISENABLED="NO" in wf_SFX_CONTENT_DAILY.XML.
# Orchestrators/bundles should respect this flag while the mapping remains unit/parity testable.
SESSION_DISABLED = True

TARGET_SCHEMA = "sfx_users"
TARGET_TABLE = "team_member"
REJECT_FILENAME = "team_member1.bad"

SOURCE_SCHEMA = StructType(
    [
        StructField("TEAM_MEMBER_ID", StringType(), True),
        StructField("TEAM_ID", StringType(), True),
        StructField("USER_ID", StringType(), True),
        StructField("ROLE_CD", StringType(), True),
        StructField("JOINED_DT", StringType(), True),
    ]
)


def _resolve_load_date(config: PipelineConfig) -> str:
    return config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date


def read_source(spark: SparkSession, config: PipelineConfig) -> DataFrame:
    """Read FF_TEAM_MEMBER pipe-delimited flat file (SKIPROWS=0, QUOTE_CHARACTER=NONE)."""
    load_date = _resolve_load_date(config)
    source_path = Path(config.landing_dir) / "users" / "TEAM_MEMBER" / f"{load_date}.psv"
    return (
        spark.read.option("header", False)
        .option("sep", "|")
        .option("quote", "\u0000")
        .option("nullValue", "")
        .option("emptyValue", "")
        .schema(SOURCE_SCHEMA)
        .csv(str(source_path))
    )


def transform(df: DataFrame) -> DataFrame:
    """Apply SQ_FF_TEAM_MEMBER (pass-through) and EXP_TEAM_MEMBER transformations."""
    return df.select(
        F.trim(F.col("TEAM_MEMBER_ID")).cast(LongType()).alias("TEAM_MEMBER_ID"),
        F.trim(F.col("TEAM_ID")).cast(LongType()).alias("TEAM_ID"),
        F.trim(F.col("USER_ID")).cast(LongType()).alias("USER_ID"),
        F.upper(F.trim(F.col("ROLE_CD"))).alias("ROLE_CD"),
        F.to_date(F.trim(F.col("JOINED_DT")), "yyyy-MM-dd").alias("JOINED_DT"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_TEAM_MEMBER and upsert into Delta table sfx_users.team_member."""
    src_df = read_source(spark, config)
    transformed_df = transform(src_df).withColumn("_row_order", F.monotonically_increasing_id())
    rows_read = transformed_df.count()

    # Target TEAM_MEMBER.TEAM_MEMBER_ID is NOT NULL PRIMARY KEY; reject NULL PK rows.
    rejected_df = transformed_df.filter(F.col("TEAM_MEMBER_ID").isNull()).drop("_row_order")
    rejected_rows = rejected_df.count()
    if rejected_rows > 0:
        write_rejects(rejected_df, config, REJECT_FILENAME, mode="overwrite")

    # Preserve PowerCenter row-by-row Update-else-Insert last-write-wins semantics on duplicate PKs.
    dedup_window = Window.partitionBy("TEAM_MEMBER_ID").orderBy(F.col("_row_order").desc())
    valid_df = (
        transformed_df.filter(F.col("TEAM_MEMBER_ID").isNotNull())
        .withColumn("_rn", F.row_number().over(dedup_window))
        .filter(F.col("_rn") == 1)
        .drop("_row_order", "_rn")
    )
    rows_written = valid_df.count()

    # Session Relational Writer: Treat source rows as=Update, Update as Update=YES,
    # Update else Insert=YES, Truncate target table option=NO.
    merge_delta(
        spark,
        valid_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        key_cols=["TEAM_MEMBER_ID"],
    )

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_read": rows_read,
        "rows_written": rows_written,
        "rejected_rows": rejected_rows,
    }


def main() -> None:
    config = PipelineConfig()
    spark = get_spark(MAPPING_NAME)
    try:
        metrics = run(spark, config)
        print(json.dumps(metrics, indent=2))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
