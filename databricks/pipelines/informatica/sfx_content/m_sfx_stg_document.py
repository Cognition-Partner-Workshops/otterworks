"""PySpark + Delta Lake implementation of Informatica mapping m_SFX_STG_DOCUMENT.

Folder:   SFX_CONTENT
Workflow: wf_SFX_CONTENT_DAILY
Session:  s_m_SFX_STG_DOCUMENT (enabled)
Source:   Flat file $PMSourceFileDir/documents/DOCUMENT/$$LOAD_DATE.psv (pipe-delimited, no header, no quote)
Target:   SFX_DOCUMENTS.STG_DOCUMENT (Truncate target table = YES, Treat source rows as = Insert)
"""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.runtime import PipelineConfig, get_spark, write_delta

MAPPING_NAME = "m_SFX_STG_DOCUMENT"
FOLDER_NAME = "SFX_CONTENT"
WORKFLOW_NAME = "wf_SFX_CONTENT_DAILY"
SESSION_NAME = "s_m_SFX_STG_DOCUMENT"
SESSION_DISABLED = False
TARGET_SCHEMA = "SFX_DOCUMENTS"
TARGET_TABLE = "STG_DOCUMENT"

FF_DOCUMENT_SCHEMA = StructType([
    StructField("DOCUMENT_ID", StringType(), True),
    StructField("FOLDER_ID", StringType(), True),
    StructField("OWNER_USER_ID", StringType(), True),
    StructField("CUSTOMER_ID", StringType(), True),
    StructField("DOCUMENT_NAME", StringType(), True),
    StructField("CREATED_DT", StringType(), True),
    StructField("STATUS_CD", StringType(), True),
    StructField("FILE_TYPE", StringType(), True),
])


def _read_ff_document(spark: SparkSession, config: PipelineConfig) -> tuple[DataFrame, Path]:
    load_date = config.param("$$LOAD_DATE") or config.param("LOAD_DATE") or config.load_date
    source_path = Path(config.landing_dir) / "documents" / "DOCUMENT" / f"{load_date}.psv"
    if not source_path.exists():
        raise FileNotFoundError(f"FF_DOCUMENT landing file not found: {source_path}")

    df = (
        spark.read
        .option("header", False)
        .option("sep", "|")
        .option("quote", "\u0000")
        .option("nullValue", "")
        .option("emptyValue", "")
        .schema(FF_DOCUMENT_SCHEMA)
        .csv(str(source_path))
    )
    return df, source_path


def _exp_document(df: DataFrame) -> DataFrame:
    return df.select(
        F.trim(F.col("DOCUMENT_ID")).cast(LongType()).alias("DOCUMENT_ID"),
        F.trim(F.col("FOLDER_ID")).cast(LongType()).alias("FOLDER_ID"),
        F.trim(F.col("OWNER_USER_ID")).cast(LongType()).alias("OWNER_USER_ID"),
        F.trim(F.col("CUSTOMER_ID")).cast(LongType()).alias("CUSTOMER_ID"),
        F.trim(F.col("DOCUMENT_NAME")).cast(StringType()).alias("DOCUMENT_NAME"),
        F.to_date(F.trim(F.col("CREATED_DT")), "yyyy-MM-dd").cast(DateType()).alias("CREATED_DT"),
        F.upper(F.trim(F.col("STATUS_CD"))).cast(StringType()).alias("STATUS_CD"),
        F.trim(F.col("FILE_TYPE")).cast(StringType()).alias("FILE_TYPE"),
    )


def run(spark: SparkSession, config: PipelineConfig) -> dict:
    """Execute m_SFX_STG_DOCUMENT and write SFX_DOCUMENTS.STG_DOCUMENT as a Delta table."""
    src_df, source_path = _read_ff_document(spark, config)
    out_df = _exp_document(src_df)
    rows_written = write_delta(
        out_df,
        config,
        TARGET_SCHEMA,
        TARGET_TABLE,
        mode="overwrite",
    )
    return {
        "mapping": MAPPING_NAME,
        "folder": FOLDER_NAME,
        "workflow": WORKFLOW_NAME,
        "session": SESSION_NAME,
        "session_disabled": SESSION_DISABLED,
        "source_file": str(source_path),
        "target_table": f"{TARGET_SCHEMA}.{TARGET_TABLE}",
        "rows_written": rows_written,
        "rejected_rows": 0,
    }


if __name__ == "__main__":
    cfg = PipelineConfig()
    spark_session = get_spark(MAPPING_NAME)
    try:
        result = run(spark_session, cfg)
        print(json.dumps(result, indent=2))
    finally:
        spark_session.stop()
