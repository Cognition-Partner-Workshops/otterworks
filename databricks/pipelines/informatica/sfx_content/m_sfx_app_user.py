"""Databricks PySpark + Delta Lake port of Informatica mapping m_SFX_APP_USER.

Folder:   SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session:  s_m_SFX_APP_USER (ISENABLED=YES, Treat source rows as=Data driven)

Transformations:
  1. SQ_STG_APP_USER (Source Qualifier)  <- SFX_USERS.STG_APP_USER
  2. LKP_APP_USER    (Lookup Procedure)  <- SFX_USERS.APP_USER on USER_ID = IN_USER_ID (static cache, Use First Value)
  3. UPD_APP_USER    (Update Strategy)   -> IIF(ISNULL(lkp_USER_ID), DD_INSERT, DD_UPDATE)
  4. APP_USER        (Relational Writer) -> SFX_USERS.APP_USER (Insert=YES, Update as Update=YES, Truncate=NO)
"""

from __future__ import annotations

import json
import os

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

MAPPING_NAME = "m_SFX_APP_USER"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_APP_USER"
SESSION_DISABLED = False

SOURCE_SCHEMA = "sfx_users"
SOURCE_TABLE = "stg_app_user"
TARGET_SCHEMA = "sfx_users"
TARGET_TABLE = "app_user"
REJECT_NAME = "app_user1.bad"

DD_INSERT = 0
DD_UPDATE = 1

TARGET_COLUMNS = ("USER_ID", "DISPLAY_NAME", "EMAIL", "STATUS_CD", "CREATED_DT")
NON_KEY_COLUMNS = ("DISPLAY_NAME", "EMAIL", "STATUS_CD", "CREATED_DT")

TARGET_SCHEMA_STRUCT = StructType([
    StructField("USER_ID", LongType(), True),
    StructField("DISPLAY_NAME", StringType(), True),
    StructField("EMAIL", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("CREATED_DT", DateType(), True),
])


def _cast_target_columns(df: DataFrame) -> DataFrame:
    return df.select(
        F.col("USER_ID").cast(LongType()).alias("USER_ID"),
        F.col("DISPLAY_NAME").cast(StringType()).alias("DISPLAY_NAME"),
        F.col("EMAIL").cast(StringType()).alias("EMAIL"),
        F.col("STATUS_CD").cast(StringType()).alias("STATUS_CD"),
        F.col("CREATED_DT").cast(DateType()).alias("CREATED_DT"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_APP_USER from Delta SFX_USERS.STG_APP_USER into Delta SFX_USERS.APP_USER."""
    # 1. SQ_STG_APP_USER: Relational Reader on SFX_USERS.STG_APP_USER
    src_df = _cast_target_columns(
        read_delta(spark, config, SOURCE_SCHEMA, SOURCE_TABLE)
    ).withColumn("_row_seq", F.monotonically_increasing_id())
    rows_read = src_df.count()

    # 2. LKP_APP_USER: Static Lookup on SFX_USERS.APP_USER (USER_ID = IN_USER_ID, Use First Value)
    target_exists = delta_exists(config, TARGET_SCHEMA, TARGET_TABLE)
    if target_exists:
        lkp_df = (
            read_delta(spark, config, TARGET_SCHEMA, TARGET_TABLE)
            .select(F.col("USER_ID").cast(LongType()).alias("lkp_USER_ID"))
            .filter(F.col("lkp_USER_ID").isNotNull())
            .dropDuplicates(["lkp_USER_ID"])
        )
        joined_df = src_df.join(
            lkp_df,
            src_df["USER_ID"] == lkp_df["lkp_USER_ID"],
            how="left",
        )
    else:
        joined_df = src_df.withColumn("lkp_USER_ID", F.lit(None).cast(LongType()))

    # 3. UPD_APP_USER: IIF(ISNULL(lkp_USER_ID), DD_INSERT, DD_UPDATE)
    routed_df = joined_df.withColumn(
        "_row_type",
        F.when(F.col("lkp_USER_ID").isNull(), F.lit(DD_INSERT)).otherwise(F.lit(DD_UPDATE)),
    ).cache()

    try:
        # Separate NOT NULL primary-key violations (USER_ID IS NULL -> reject)
        null_key_rejects = routed_df.filter(F.col("USER_ID").isNull()).select(*TARGET_COLUMNS)
        valid_df = routed_df.filter(F.col("USER_ID").isNotNull())

        # DD_INSERT: static lookup means duplicate USER_IDs in the same insert batch hit PK conflict
        # on subsequent rows -> first wins, duplicates are rejected to app_user1.bad
        insert_window = Window.partitionBy("USER_ID").orderBy(F.col("_row_seq").asc())
        insert_candidates = valid_df.filter(F.col("_row_type") == DD_INSERT).withColumn(
            "_rn", F.row_number().over(insert_window)
        )
        insert_df = insert_candidates.filter(F.col("_rn") == 1).select(*TARGET_COLUMNS)
        dup_insert_rejects = insert_candidates.filter(F.col("_rn") > 1).select(*TARGET_COLUMNS)

        # DD_UPDATE: sequential SQL UPDATE semantics -> last row per USER_ID wins
        update_window = Window.partitionBy("USER_ID").orderBy(F.col("_row_seq").desc())
        update_df = (
            valid_df.filter(F.col("_row_type") == DD_UPDATE)
            .withColumn("_rn", F.row_number().over(update_window))
            .filter(F.col("_rn") == 1)
            .select(*TARGET_COLUMNS)
        )

        rejects_df = null_key_rejects.unionByName(dup_insert_rejects)
        rejected_rows = rejects_df.count()
        if rejected_rows > 0:
            write_rejects(rejects_df, config, REJECT_NAME, mode="overwrite")

        rows_inserted = insert_df.count()
        rows_updated = update_df.count()

        # 4. APP_USER: Relational Writer (Insert=YES, Update as Update=YES, Update else Insert=NO, Truncate=NO)
        if not target_exists:
            write_delta(insert_df, config, TARGET_SCHEMA, TARGET_TABLE, mode="overwrite")
        else:
            if rows_inserted > 0:
                merge_delta(
                    spark,
                    insert_df,
                    config,
                    TARGET_SCHEMA,
                    TARGET_TABLE,
                    key_cols=["USER_ID"],
                    insert_only=True,
                )
            if rows_updated > 0:
                merge_delta(
                    spark,
                    update_df,
                    config,
                    TARGET_SCHEMA,
                    TARGET_TABLE,
                    key_cols=["USER_ID"],
                    update_cols=list(NON_KEY_COLUMNS),
                    update_only=True,
                )
    finally:
        routed_df.unpersist()

    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "source_table": f"{SOURCE_SCHEMA}.{SOURCE_TABLE}",
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_read": rows_read,
        "rows_inserted": rows_inserted,
        "rows_updated": rows_updated,
        "rows_written": rows_inserted + rows_updated,
        "rejected_rows": rejected_rows,
    }


def main() -> None:
    config = PipelineConfig(
        delta_root=os.environ.get("DATABRICKS_DELTA_ROOT") or PipelineConfig().delta_root,
        landing_dir=os.environ.get("LANDING_DIR") or PipelineConfig().landing_dir,
        load_date=os.environ.get("LOAD_DATE", "20261109"),
    )
    spark = get_spark(MAPPING_NAME)
    metrics = run(spark, config)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
