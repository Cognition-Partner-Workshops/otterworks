"""Parity tests for the `audit` domain Spark -> Databricks PySpark + Delta Lake pipelines."""

from __future__ import annotations

import csv
import datetime as dt
import runpy
import sys
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts
from databricks.common.runtime import (
    PipelineConfig,
    delta_exists,
    read_delta,
)
from databricks.pipelines.spark.audit import (
    audit_actor_activity_join,
    audit_archive_resort,
    audit_daily_summary,
    compliance_flag_rules,
    lake_compaction_audit,
    security_alert_anomaly,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
LEGACY_PY_DIR = REPO_ROOT / "etl" / "spark" / "jobs" / "py"


class _NonStoppingSparkProxy:
    """Delegate all SparkSession calls to the shared test session except stop()."""

    def __init__(self, spark):
        self._spark = spark

    def stop(self) -> None:
        return None

    def __getattr__(self, name: str):
        return getattr(self._spark, name)


def _run_legacy_py_job(spark, monkeypatch, job_name: str, landing_dir: Path, lake_dir: Path) -> Path:
    """Execute a legacy Python Spark job into a local Parquet lake using the shared SparkSession."""
    if str(LEGACY_PY_DIR) not in sys.path:
        sys.path.insert(0, str(LEGACY_PY_DIR))

    import common.runtime as legacy_runtime  # noqa: E402

    monkeypatch.setenv("LANDING_DIR", str(landing_dir))
    monkeypatch.setenv("LAKE_DIR", str(lake_dir))

    proxy = _NonStoppingSparkProxy(spark)
    monkeypatch.setattr(legacy_runtime, "session", lambda _name: proxy)

    def _save_parquet_only(frame, area, name, jdbc_table=None, mode="overwrite"):
        target = lake_dir / area / name
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.write.mode(mode).parquet(str(target))

    monkeypatch.setattr(legacy_runtime, "save", _save_parquet_only)

    prev_policy = spark.conf.get("spark.sql.legacy.timeParserPolicy")
    spark.conf.set("spark.sql.legacy.timeParserPolicy", "EXCEPTION")
    try:
        runpy.run_path(str(LEGACY_PY_DIR / f"{job_name}.py"), run_name="__main__")
    finally:
        spark.conf.set("spark.sql.legacy.timeParserPolicy", prev_policy)
    return lake_dir / "audit" / job_name


def _make_config(tmp_path: Path, spark_fixture_dir: Path) -> PipelineConfig:
    return PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(spark_fixture_dir),
    )


def _read_psv_rows(landing_dir: Path, area: str, table: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted((landing_dir / area / table).glob("*.psv")):
        with path.open(encoding="utf-8", newline="") as handle:
            rows.extend(csv.DictReader(handle, delimiter="|"))
    return rows


def test_audit_daily_summary_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)
    summary = audit_daily_summary.run(spark, cfg)

    assert summary["job"] == "audit_daily_summary"
    assert summary["domain"] == "audit"
    assert summary["target_schema"] == "sfx_spark_audit"
    assert summary["target_table"] == "audit_daily_summary"
    assert delta_exists(cfg, "sfx_spark_audit", "audit_daily_summary")

    actual_df = read_delta(spark, cfg, "sfx_spark_audit", "audit_daily_summary")
    assert [(f.name, f.dataType.simpleString()) for f in actual_df.schema.fields] == [
        ("EVENT_DATE", "date"),
        ("EVENT_TYPE", "string"),
        ("EVENT_COUNT", "bigint"),
        ("ACTORS", "bigint"),
    ]

    # Independent reference computation of AuditDailySummary.scala from raw PSV landing files
    groups: dict[tuple[dt.date, str], list[str | None]] = {}
    for row in _read_psv_rows(spark_fixture_dir, "audit", "AUDIT_EVENT"):
        event_date = dt.date.fromisoformat(row["EVENT_AT"][:10])
        event_type = row["EVENT_TYPE"]
        actor = row["ACTOR_USER_ID"] if row["ACTOR_USER_ID"] != "" else None
        groups.setdefault((event_date, event_type), []).append(actor)

    expected_rows = [
        {
            "EVENT_DATE": event_date,
            "EVENT_TYPE": event_type,
            "EVENT_COUNT": len(actors),
            "ACTORS": len({a for a in actors if a is not None}),
        }
        for (event_date, event_type), actors in groups.items()
    ]

    actual_rows = df_to_dicts(actual_df)
    assert summary["rows_written"] == len(expected_rows) > 0
    assert sum(r["EVENT_COUNT"] for r in actual_rows) == 2000
    assert_parity(expected_rows, actual_rows, key_cols=["EVENT_DATE", "EVENT_TYPE"])


def test_audit_actor_activity_join_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    cfg = _make_config(tmp_path, spark_fixture_dir)
    summary = audit_actor_activity_join.run(spark, cfg)

    assert summary["job"] == "audit_actor_activity_join"
    assert summary["domain"] == "audit"
    assert summary["target_schema"] == "sfx_spark_audit"
    assert summary["target_table"] == "audit_actor_activity_join"
    assert delta_exists(cfg, "sfx_spark_audit", "audit_actor_activity_join")

    legacy_path = _run_legacy_py_job(
        spark, monkeypatch, "audit_actor_activity_join", spark_fixture_dir, tmp_path / "legacy_lake"
    )
    oracle_rows = df_to_dicts(spark.read.parquet(str(legacy_path)))
    target_rows = df_to_dicts(read_delta(spark, cfg, "sfx_spark_audit", "audit_actor_activity_join"))

    assert summary["rows_written"] == len(oracle_rows) > 0
    assert_parity(oracle_rows, target_rows, key_cols=["USER_KEY", "AUDIT_EVENT_ID", "ACTIVITY_DATE"])


def test_security_alert_anomaly_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    cfg = _make_config(tmp_path, spark_fixture_dir)
    summary = security_alert_anomaly.run(spark, cfg)

    assert summary["job"] == "security_alert_anomaly"
    assert summary["domain"] == "audit"
    assert summary["target_schema"] == "sfx_spark_audit"
    assert summary["target_table"] == "security_alert_anomaly"
    assert delta_exists(cfg, "sfx_spark_audit", "security_alert_anomaly")

    target_df = read_delta(spark, cfg, "sfx_spark_audit", "security_alert_anomaly")
    assert [(f.name, f.dataType.simpleString()) for f in target_df.schema.fields] == [
        ("ALERT_ID", "bigint"),
        ("USER_ID", "bigint"),
        ("SCORE", "double"),
        ("Z_SCORE", "double"),
    ]

    legacy_path = _run_legacy_py_job(
        spark, monkeypatch, "security_alert_anomaly", spark_fixture_dir, tmp_path / "legacy_lake"
    )
    oracle_rows = df_to_dicts(spark.read.parquet(str(legacy_path)))
    target_rows = df_to_dicts(target_df)

    assert summary["rows_written"] == len(oracle_rows) == 2000
    assert_parity(oracle_rows, target_rows, key_cols=["ALERT_ID"], float_tol=1e-6)


def test_lake_compaction_audit_parity(spark, spark_fixture_dir, tmp_path):
    # Test both when upstream Delta exists and standalone auto-materialization
    cfg = _make_config(tmp_path / "run_with_upstream", spark_fixture_dir)
    upstream_summary = audit_daily_summary.run(spark, cfg)
    summary = lake_compaction_audit.run(spark, cfg)

    assert summary["job"] == "lake_compaction_audit"
    assert summary["domain"] == "audit"
    assert summary["target_schema"] == "sfx_spark_audit"
    assert summary["target_table"] == "lake_compaction_audit"
    assert delta_exists(cfg, "sfx_spark_audit", "lake_compaction_audit")

    # Legacy compaction oracle: read audit_daily_summary parquet and coalesce(2) into parquet
    legacy_upstream = tmp_path / "legacy_lake" / "audit" / "audit_daily_summary"
    legacy_compacted = tmp_path / "legacy_lake" / "audit" / "lake_compaction_audit"
    read_delta(spark, cfg, "sfx_spark_audit", "audit_daily_summary").write.mode("overwrite").parquet(
        str(legacy_upstream)
    )
    spark.read.parquet(str(legacy_upstream)).coalesce(2).write.mode("overwrite").parquet(
        str(legacy_compacted)
    )

    oracle_rows = df_to_dicts(spark.read.parquet(str(legacy_compacted)))
    target_rows = df_to_dicts(read_delta(spark, cfg, "sfx_spark_audit", "lake_compaction_audit"))

    assert summary["rows_written"] == upstream_summary["rows_written"] == len(oracle_rows) > 0
    assert_parity(oracle_rows, target_rows, key_cols=["EVENT_DATE", "EVENT_TYPE"])

    # Verify standalone execution auto-materializes audit_daily_summary when absent
    standalone_cfg = _make_config(tmp_path / "run_standalone", spark_fixture_dir)
    standalone_summary = lake_compaction_audit.run(spark, standalone_cfg)
    standalone_rows = df_to_dicts(read_delta(spark, standalone_cfg, "sfx_spark_audit", "lake_compaction_audit"))
    assert standalone_summary["rows_written"] == len(oracle_rows)
    assert_parity(oracle_rows, standalone_rows, key_cols=["EVENT_DATE", "EVENT_TYPE"])


def test_audit_archive_resort_parity(spark, spark_fixture_dir, tmp_path, monkeypatch):
    cfg = _make_config(tmp_path, spark_fixture_dir)
    summary = audit_archive_resort.run(spark, cfg)

    assert summary["job"] == "audit_archive_resort"
    assert summary["domain"] == "audit"
    assert summary["target_schema"] == "sfx_spark_audit"
    assert summary["target_table"] == "audit_archive_resort"
    assert delta_exists(cfg, "sfx_spark_audit", "audit_archive_resort")

    legacy_path = _run_legacy_py_job(
        spark, monkeypatch, "audit_archive_resort", spark_fixture_dir, tmp_path / "legacy_lake"
    )
    oracle_df = spark.read.parquet(str(legacy_path))
    target_df = read_delta(spark, cfg, "sfx_spark_audit", "audit_archive_resort")

    assert target_df.schema == oracle_df.schema
    oracle_rows = df_to_dicts(oracle_df)
    target_rows = df_to_dicts(target_df)

    assert summary["rows_written"] == len(oracle_rows) == 2000
    assert_parity(oracle_rows, target_rows, key_cols=["EVENT_TYPE", "EVENT_AT", "AUDIT_EVENT_ARCHIVE_ID"])


def test_compliance_flag_rules_parity(spark, spark_fixture_dir, tmp_path):
    cfg = _make_config(tmp_path, spark_fixture_dir)
    summary = compliance_flag_rules.run(spark, cfg)

    assert summary["job"] == "compliance_flag_rules"
    assert summary["domain"] == "audit"
    assert summary["target_schema"] == "sfx_spark_audit"
    assert summary["target_table"] == "compliance_flag_rules"
    assert delta_exists(cfg, "sfx_spark_audit", "compliance_flag_rules")

    actual_df = read_delta(spark, cfg, "sfx_spark_audit", "compliance_flag_rules")
    assert [(f.name, f.dataType.simpleString()) for f in actual_df.schema.fields] == [
        ("FLAG_ID", "bigint"),
        ("DOCUMENT_ID", "bigint"),
        ("SEVERITY", "int"),
        ("DISPOSITION", "string"),
    ]

    # Independent reference computation of ComplianceFlagRules.scala from raw PSV landing files
    expected_rows = []
    for row in _read_psv_rows(spark_fixture_dir, "audit", "COMPLIANCE_FLAG"):
        severity = int(row["SEVERITY"])
        status = row["STATUS"]
        if status == "closed":
            disposition = "resolved"
        elif severity >= 7000:
            disposition = "review"
        else:
            disposition = "monitor"
        expected_rows.append(
            {
                "FLAG_ID": int(row["COMPLIANCE_FLAG_ID"]),
                "DOCUMENT_ID": int(row["DOCUMENT_ID"]),
                "SEVERITY": severity,
                "DISPOSITION": disposition,
            }
        )

    actual_rows = df_to_dicts(actual_df)
    assert summary["rows_written"] == len(expected_rows) == 2000
    assert {r["DISPOSITION"] for r in actual_rows} == {"resolved", "review", "monitor"}
    assert_parity(expected_rows, actual_rows, key_cols=["FLAG_ID"])
