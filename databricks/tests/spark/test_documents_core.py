"""Parity tests for the `documents_core` batch of legacy Spark -> Databricks pipelines."""

from __future__ import annotations

import csv
import datetime as dt
import re
from collections import defaultdict
from pathlib import Path

from pyspark.sql import functions as F
from pyspark.sql.types import StringType

from databricks.common.parity import assert_parity, df_to_dicts
from databricks.common.runtime import PipelineConfig, read_delta, read_spark_landing
from databricks.pipelines.spark.documents import (
    docs_event_export_hourly,
    docs_search_log_parse,
    docs_share_activity,
    docs_storage_by_owner,
    docs_tag_normalize,
    lake_compaction_documents,
)


def _make_config(tmp_path: Path, spark_fixture_dir: Path, params: dict[str, str] | None = None) -> PipelineConfig:
    return PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
        params=params or {},
    )


def _read_psv_rows(spark_fixture_dir: Path, area: str, table: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted((spark_fixture_dir / area / table).glob("*.psv")):
        with path.open(encoding="utf-8", newline="") as handle:
            rows.extend(csv.DictReader(handle, delimiter="|"))
    return rows


def test_docs_storage_by_owner_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)

    # Legacy Python job logic -> temp Parquet lake
    read_spark_landing(spark, cfg, "DOCUMENT").createOrReplaceTempView("DOCUMENT")
    read_spark_landing(spark, cfg, "FILE_OBJECT").createOrReplaceTempView("FILE_OBJECT")
    read_spark_landing(spark, cfg, "APP_USER").createOrReplaceTempView("APP_USER")
    legacy_df = spark.sql(
        """
        SELECT u.USER_ID, u.EMAIL, COUNT(*) FILE_COUNT, SUM(f.SIZE_BYTES) SIZE_BYTES
        FROM DOCUMENT d JOIN FILE_OBJECT f ON d.DOCUMENT_ID = f.DOCUMENT_ID
        JOIN APP_USER u ON d.OWNER_USER_ID = u.USER_ID GROUP BY u.USER_ID, u.EMAIL
        """
    )
    legacy_path = str(tmp_path / "legacy_lake" / "documents" / "docs_storage_by_owner")
    legacy_df.write.mode("overwrite").parquet(legacy_path)
    oracle_rows = df_to_dicts(spark.read.parquet(legacy_path))

    # Databricks Delta pipeline
    meta = docs_storage_by_owner.run(spark, cfg)
    assert meta["job"] == "docs_storage_by_owner"
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == "docs_storage_by_owner"

    target_df = read_delta(spark, cfg, "sfx_spark_documents", "docs_storage_by_owner")
    target_rows = df_to_dicts(target_df)
    assert meta["rows_written"] == len(target_rows) > 0
    assert_parity(oracle_rows, target_rows, key_cols=["USER_ID", "EMAIL"])


def test_docs_share_activity_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)

    # Independent pure-Python reference computation of DocsShareActivity.scala:
    # SELECT d.OWNER_USER_ID, s.PERMISSION, COUNT(*) SHARES,
    #        COUNT(DISTINCT s.SHARED_WITH_USER_ID) RECIPIENTS
    # FROM DOC_SHARE s JOIN DOCUMENT d ON s.DOCUMENT_ID = d.DOCUMENT_ID
    # GROUP BY d.OWNER_USER_ID, s.PERMISSION
    docs_by_id: dict[int, list[int]] = defaultdict(list)
    for row in _read_psv_rows(spark_fixture_dir, "documents", "DOCUMENT"):
        docs_by_id[int(row["DOCUMENT_ID"])].append(int(row["OWNER_USER_ID"]))

    share_counts: dict[tuple[int, str], int] = defaultdict(int)
    recipients: dict[tuple[int, str], set[int]] = defaultdict(set)
    for row in _read_psv_rows(spark_fixture_dir, "documents", "DOC_SHARE"):
        doc_id = int(row["DOCUMENT_ID"])
        permission = row["PERMISSION"]
        shared_with = int(row["SHARED_WITH_USER_ID"])
        for owner_id in docs_by_id.get(doc_id, []):
            key = (owner_id, permission)
            share_counts[key] += 1
            recipients[key].add(shared_with)

    oracle_rows = [
        {
            "OWNER_USER_ID": owner_id,
            "PERMISSION": permission,
            "SHARES": count,
            "RECIPIENTS": len(recipients[(owner_id, permission)]),
        }
        for (owner_id, permission), count in share_counts.items()
    ]

    meta = docs_share_activity.run(spark, cfg)
    assert meta["job"] == "docs_share_activity"
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == "docs_share_activity"

    target_df = read_delta(spark, cfg, "sfx_spark_documents", "docs_share_activity")
    assert target_df.columns == ["OWNER_USER_ID", "PERMISSION", "SHARES", "RECIPIENTS"]
    target_rows = df_to_dicts(target_df)
    assert meta["rows_written"] == len(target_rows) == len(oracle_rows) > 0
    assert_parity(oracle_rows, target_rows, key_cols=["OWNER_USER_ID", "PERMISSION"])


def test_docs_search_log_parse_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)

    # Legacy Python job logic (Python regex UDF) -> temp Parquet lake
    @F.udf(StringType())
    def legacy_parse_action(line):
        match = re.search(r"action=(\w+)", line or "")
        return match.group(1) if match else None

    legacy_df = read_spark_landing(spark, cfg, "SEARCH_INDEX_LOG").withColumn(
        "PARSED_ACTION", legacy_parse_action(F.col("RAW_LINE"))
    )
    legacy_path = str(tmp_path / "legacy_lake" / "documents" / "docs_search_log_parse")
    legacy_df.write.mode("overwrite").parquet(legacy_path)
    oracle_rows = df_to_dicts(spark.read.parquet(legacy_path))

    # Databricks Delta pipeline
    meta = docs_search_log_parse.run(spark, cfg)
    assert meta["job"] == "docs_search_log_parse"
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == "docs_search_log_parse"

    target_df = read_delta(spark, cfg, "sfx_spark_documents", "docs_search_log_parse")
    target_rows = df_to_dicts(target_df)
    assert meta["rows_written"] == len(target_rows) == 2000
    assert_parity(oracle_rows, target_rows, key_cols=["SEARCH_INDEX_LOG_ID"])


def test_docs_tag_normalize_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)

    # Legacy Python job logic (Python regex UDF) -> temp Parquet lake
    @F.udf(StringType())
    def legacy_normalize(tag):
        return re.sub(r"\s+", "-", (tag or "").strip().lower())

    legacy_df = read_spark_landing(spark, cfg, "DOC_TAG").withColumn(
        "NORMALIZED_TAG", legacy_normalize(F.col("TAG"))
    )
    legacy_path = str(tmp_path / "legacy_lake" / "documents" / "docs_tag_normalize")
    legacy_df.write.mode("overwrite").parquet(legacy_path)
    oracle_rows = df_to_dicts(spark.read.parquet(legacy_path))

    # Databricks Delta pipeline
    meta = docs_tag_normalize.run(spark, cfg)
    assert meta["job"] == "docs_tag_normalize"
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == "docs_tag_normalize"

    target_df = read_delta(spark, cfg, "sfx_spark_documents", "docs_tag_normalize")
    target_rows = df_to_dicts(target_df)
    assert meta["rows_written"] == len(target_rows) == 2000
    assert_parity(oracle_rows, target_rows, key_cols=["DOC_TAG_ID"])


def test_docs_event_export_hourly_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)

    # Legacy Python job logic -> temp Parquet lake
    legacy_events = read_spark_landing(spark, cfg, "DOCUMENT").withColumn(
        "EXPORT_BUCKET", F.pmod(F.col("DOCUMENT_ID"), F.col("DOCUMENT_ID") * 0 + 10000)
    )
    legacy_path = str(tmp_path / "legacy_lake" / "documents" / "docs_event_export_hourly")
    legacy_events.repartition(8, "EXPORT_BUCKET").write.mode("overwrite").parquet(legacy_path)
    oracle_rows = df_to_dicts(spark.read.parquet(legacy_path))

    # Databricks Delta pipeline
    meta = docs_event_export_hourly.run(spark, cfg)
    assert meta["job"] == "docs_event_export_hourly"
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == "docs_event_export_hourly"

    target_df = read_delta(spark, cfg, "sfx_spark_documents", "docs_event_export_hourly")
    assert target_df.columns == [
        "DOCUMENT_ID",
        "OWNER_USER_ID",
        "FOLDER_ID",
        "TITLE",
        "CREATED_AT",
        "STATUS",
        "EXPORT_BUCKET",
    ]
    target_rows = df_to_dicts(target_df)
    assert meta["rows_written"] == len(target_rows) == 2000
    assert_parity(oracle_rows, target_rows, key_cols=["DOCUMENT_ID"])


def test_lake_compaction_documents_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)

    # Independent pure-Python reference computation of LakeCompactionDocuments.scala
    # (compacting docs_event_export_hourly = DOCUMENT + EXPORT_BUCKET = DOCUMENT_ID % 10000)
    oracle_rows = [
        {
            "DOCUMENT_ID": int(row["DOCUMENT_ID"]),
            "OWNER_USER_ID": int(row["OWNER_USER_ID"]),
            "FOLDER_ID": int(row["FOLDER_ID"]),
            "TITLE": row["TITLE"],
            "CREATED_AT": dt.datetime.fromisoformat(row["CREATED_AT"]),
            "STATUS": row["STATUS"],
            "EXPORT_BUCKET": int(row["DOCUMENT_ID"]) % 10000,
        }
        for row in _read_psv_rows(spark_fixture_dir, "documents", "DOCUMENT")
    ]

    # Run upstream docs_event_export_hourly first, then compact with lake_compaction_documents
    docs_event_export_hourly.run(spark, cfg)
    meta = lake_compaction_documents.run(spark, cfg)
    assert meta["job"] == "lake_compaction_documents"
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == "lake_compaction_documents"

    target_df = read_delta(spark, cfg, "sfx_spark_documents", "lake_compaction_documents")
    assert target_df.columns == [
        "DOCUMENT_ID",
        "OWNER_USER_ID",
        "FOLDER_ID",
        "TITLE",
        "CREATED_AT",
        "STATUS",
        "EXPORT_BUCKET",
    ]
    target_rows = df_to_dicts(target_df)
    assert meta["rows_written"] == len(target_rows) == 2000
    assert_parity(oracle_rows, target_rows, key_cols=["DOCUMENT_ID"])

    # Verify compacted Delta table has <= 4 active parquet data files (coalesce(4))
    compacted_dir = Path(cfg.table_path("sfx_spark_documents", "lake_compaction_documents"))
    parquet_files = [p for p in compacted_dir.glob("*.parquet") if p.is_file()]
    assert 1 <= len(parquet_files) <= 4

    # Also verify standalone fallback when upstream Delta table is absent
    standalone_cfg = _make_config(tmp_path / "standalone", spark_fixture_dir)
    standalone_meta = lake_compaction_documents.run(spark, standalone_cfg)
    assert standalone_meta["rows_written"] == 2000
    standalone_rows = df_to_dicts(read_delta(spark, standalone_cfg, "sfx_spark_documents", "lake_compaction_documents"))
    assert_parity(oracle_rows, standalone_rows, key_cols=["DOCUMENT_ID"])
