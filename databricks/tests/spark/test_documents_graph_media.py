"""Parity tests for the documents_graph_media Spark -> Databricks Delta batch."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pyspark import cloudpickle

from databricks.common.parity import assert_parity, df_to_dicts
from databricks.common.runtime import PipelineConfig, delta_exists, read_delta
from databricks.pipelines.spark.documents import (
    collab_session_sessionize,
    doc_share_graph_reach,
    doc_version_diff_stats,
    docs_folder_tree_walk,
    file_object_binary_extract,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
LEGACY_PY_DIR = REPO_ROOT / "etl" / "spark" / "jobs" / "py"


def _run_legacy_python_job(
    spark,
    monkeypatch,
    spark_fixture_dir: Path,
    lake_dir: Path,
    job_name: str,
    replace_opt_landing: bool = False,
):
    """Execute the legacy PySpark job against spark_fixture_dir into a temp Parquet lake."""
    monkeypatch.setenv("LANDING_DIR", str(spark_fixture_dir))
    monkeypatch.setenv("LAKE_DIR", str(lake_dir))
    monkeypatch.setattr(spark, "stop", lambda: None)

    legacy_dir_str = str(LEGACY_PY_DIR)
    if legacy_dir_str not in sys.path:
        sys.path.insert(0, legacy_dir_str)

    import common.binary_documents as legacy_binary_documents
    import common.runtime as legacy_runtime

    cloudpickle.register_pickle_by_value(legacy_binary_documents)
    monkeypatch.setattr(legacy_runtime, "session", lambda _name: spark)

    script_path = LEGACY_PY_DIR / f"{job_name}.py"
    source = script_path.read_text(encoding="utf-8")
    if replace_opt_landing:
        source = source.replace(
            "/opt/landing/documents/FILE_OBJECT_BLOBS/*",
            f"{spark_fixture_dir}/documents/FILE_OBJECT_BLOBS/*",
        )

    exec_globals = {"__name__": "__main__", "__file__": str(script_path)}
    exec(compile(source, str(script_path), "exec"), exec_globals)

    return spark.read.parquet(str(lake_dir / "documents" / job_name))


@pytest.mark.parametrize(
    ("module", "job_name", "key_cols", "replace_opt_landing"),
    [
        (docs_folder_tree_walk, "docs_folder_tree_walk", ["FOLDER_ID"], False),
        (doc_share_graph_reach, "doc_share_graph_reach", ["USER_ID"], False),
        (
            collab_session_sessionize,
            "collab_session_sessionize",
            ["USER_ID", "DOCUMENT_ID", "SESSION_NUMBER"],
            False,
        ),
        (
            doc_version_diff_stats,
            "doc_version_diff_stats",
            ["DOC_VERSION_ID"],
            False,
        ),
        (
            file_object_binary_extract,
            "file_object_binary_extract",
            ["FILE_OBJECT_ID"],
            True,
        ),
    ],
)
def test_documents_graph_media_parity(
    spark,
    spark_fixture_dir,
    tmp_path,
    monkeypatch,
    module,
    job_name,
    key_cols,
    replace_opt_landing,
):
    legacy_lake = tmp_path / "legacy_lake"
    oracle_df = _run_legacy_python_job(
        spark,
        monkeypatch,
        spark_fixture_dir,
        legacy_lake,
        job_name,
        replace_opt_landing=replace_opt_landing,
    )
    oracle_rows = df_to_dicts(oracle_df)

    config = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
    )
    meta = module.run(spark, config)

    assert meta["job"] == job_name
    assert meta["domain"] == "documents"
    assert meta["target_schema"] == "sfx_spark_documents"
    assert meta["target_table"] == job_name
    assert delta_exists(config, "sfx_spark_documents", job_name)

    target_df = read_delta(spark, config, "sfx_spark_documents", job_name)
    target_rows = df_to_dicts(target_df)

    assert meta["rows_written"] == len(target_rows)
    assert len(target_rows) > 0
    assert oracle_df.columns == target_df.columns

    assert_parity(oracle_rows, target_rows, key_cols=key_cols, float_tol=1e-6)


def test_file_object_binary_extract_media_types(spark, spark_fixture_dir, tmp_path):
    """Verify binary extraction decodes real PDF/DOCX/ZIP blobs and SHA-256 digests."""
    config = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
    )
    file_object_binary_extract.run(spark, config)
    rows = df_to_dicts(read_delta(spark, config, "sfx_spark_documents", "file_object_binary_extract"))
    media_types = {r["MEDIA_TYPE"] for r in rows}
    assert "application/pdf" in media_types
    assert all(isinstance(r["SHA256"], str) and len(r["SHA256"]) == 64 for r in rows)
