"""Parity and behavioral tests for m_SFX_SECURITY_ALERT (SFX_AUDIT / wf_SFX_AUDIT_DAILY)."""

from __future__ import annotations

from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_audit.m_sfx_security_alert import (
    REJECT_NAME,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_parity_against_powercenter_oracle(spark, infa_oracle, infa_config):
    """Target Delta table matches PowerCenter oracle row-for-row and column-for-column."""
    infa_oracle["run_workflow"](
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        mappings="m_SFX_SECURITY_ALERT",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], TARGET_SCHEMA, TARGET_TABLE)

    metrics = run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    res = assert_parity(oracle_rows, target_rows, key_cols=["ALERT_ID"])
    assert res.passed
    assert res.oracle_count == 61
    assert res.target_count == 61

    assert metrics["mapping"] == "m_SFX_SECURITY_ALERT"
    assert metrics["session_disabled"] is False
    assert metrics["rows_read"] == 64
    assert metrics["critical_rows"] == 15
    assert metrics["standard_rows"] == 46
    assert metrics["rows_written"] == 61
    assert metrics["rejected_rows"] == 3

    # Verify CRITICAL/HIGH OPEN alerts were escalated while MEDIUM/LOW OPEN stayed OPEN
    by_id = {r["ALERT_ID"]: r for r in target_rows}
    assert by_id[5500003]["SEVERITY_CD"] == "HIGH"
    assert by_id[5500003]["STATUS_CD"] == "ESCALATED"
    assert by_id[5500009]["SEVERITY_CD"] == "CRITICAL"
    assert by_id[5500009]["STATUS_CD"] == "ESCALATED"
    assert by_id[5500001]["SEVERITY_CD"] == "LOW"
    assert by_id[5500001]["STATUS_CD"] == "OPEN"

    # Verify rejected DEFAULT1 rows (INFO severity) are recorded in rejects and absent from target
    reject_rows = df_to_dicts(spark.read.format("delta").load(infa_config.reject_path(REJECT_NAME)))
    assert len(reject_rows) == 3
    assert {r["SEVERITY_CD"] for r in reject_rows} == {"INFO"}
    for r in reject_rows:
        assert r["ALERT_ID"] not in by_id


def test_rerun_idempotency_and_upsert_semantics(spark, infa_config, tmp_path):
    """DD_UPDATE + Update else Insert = YES is idempotent on rerun and upserts changed/new rows."""
    m1 = run(spark, infa_config)
    first_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    # Idempotent rerun on the same landing file
    m2 = run(spark, infa_config)
    second_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert m1["rows_written"] == m2["rows_written"] == 61
    assert_parity(first_rows, second_rows, key_cols=["ALERT_ID"])

    # Second batch updates an existing alert (5500001: LOW/OPEN -> HIGH/OPEN => ESCALATED)
    # and inserts a new alert (5599999: MEDIUM/ACK) while preserving all other 60 rows.
    next_landing = tmp_path / "landing_day2"
    alert_dir = next_landing / "audit" / "SECURITY_ALERT"
    alert_dir.mkdir(parents=True)
    (alert_dir / "20261110.psv").write_text(
        "\n".join([
            "5500001|500047|2000999|2026-11-10 09:00:00|HIGH|OPEN",
            "5599999|500001||2026-11-10 10:15:30|MEDIUM|ACK",
        ]) + "\n",
        encoding="utf-8",
    )

    day2_config = PipelineConfig(
        delta_root=infa_config.delta_root,
        landing_dir=str(next_landing),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    m3 = run(spark, day2_config)
    assert m3["rows_written"] == 2
    assert m3["rejected_rows"] == 0

    after_rows = df_to_dicts(read_delta(spark, day2_config, TARGET_SCHEMA, TARGET_TABLE))
    assert len(after_rows) == 62
    by_id = {r["ALERT_ID"]: r for r in after_rows}
    assert by_id[5500001]["DOCUMENT_ID"] == 2000999
    assert by_id[5500001]["SEVERITY_CD"] == "HIGH"
    assert by_id[5500001]["STATUS_CD"] == "ESCALATED"
    assert by_id[5599999]["DOCUMENT_ID"] is None
    assert by_id[5599999]["SEVERITY_CD"] == "MEDIUM"
    assert by_id[5599999]["STATUS_CD"] == "ACK"


def test_null_semantics_normalization_and_param_override(spark, tmp_path):
    """Verify PowerCenter NULL routing/IIF semantics, trimming/uppercasing, and $$LOAD_DATE override."""
    landing = tmp_path / "landing_custom"
    alert_dir = Path(landing) / "audit" / "SECURITY_ALERT"
    alert_dir.mkdir(parents=True)
    (alert_dir / "20261115.psv").write_text(
        "\n".join([
            "6000001|500001||2026-11-15 01:02:03|  high | open ",
            "6000002|500002|2000002|2026-11-15 02:03:04|CRITICAL|",
            "6000003|500003|2000003|2026-11-15 03:04:05||OPEN",
            "6000004|500004|2000004|2026-11-15 04:05:06|DEBUG|OPEN",
            "6000005|500005||2026-11-15 05:06:07| low | ack ",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta_custom"),
        landing_dir=str(landing),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261115"},
    )
    metrics = run(spark, cfg)
    assert metrics["rows_read"] == 5
    assert metrics["critical_rows"] == 2
    assert metrics["standard_rows"] == 1
    assert metrics["rows_written"] == 3
    assert metrics["rejected_rows"] == 2

    target_rows = df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE))
    by_id = {r["ALERT_ID"]: r for r in target_rows}
    assert set(by_id.keys()) == {6000001, 6000002, 6000005}
    # Trimmed + uppercased + escalated
    assert by_id[6000001]["SEVERITY_CD"] == "HIGH"
    assert by_id[6000001]["STATUS_CD"] == "ESCALATED"
    # CRITICAL with NULL status stays NULL (IIF NULL condition = FALSE)
    assert by_id[6000002]["SEVERITY_CD"] == "CRITICAL"
    assert by_id[6000002]["STATUS_CD"] is None
    # Trimmed + uppercased STANDARD
    assert by_id[6000005]["SEVERITY_CD"] == "LOW"
    assert by_id[6000005]["STATUS_CD"] == "ACK"

    reject_rows = df_to_dicts(spark.read.format("delta").load(cfg.reject_path(REJECT_NAME)))
    assert {r["ALERT_ID"] for r in reject_rows} == {6000003, 6000004}
