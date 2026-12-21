"""Parity and behavior tests for Informatica mapping m_SFX_STG_AUDIT_EVENT."""

from __future__ import annotations

from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_audit.m_sfx_stg_audit_event import (
    REJECT_NAME,
    SESSION_DISABLED,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_m_sfx_stg_audit_event_parity(spark, infa_oracle, infa_config):
    """Prove exact row-for-row, column-for-column parity against the PowerCenter oracle."""
    infa_oracle["run_workflow"](
        "SFX_AUDIT",
        "wf_SFX_AUDIT_DAILY",
        mappings="m_SFX_STG_AUDIT_EVENT",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_audit", "stg_audit_event")
    assert len(oracle_rows) > 0

    metrics = run(spark, infa_config)
    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert SESSION_DISABLED is False
    assert metrics["mapping"] == "m_SFX_STG_AUDIT_EVENT"
    assert metrics["target_table"] == "SFX_AUDIT.STG_AUDIT_EVENT"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    res = assert_parity(oracle_rows, target_rows, key_cols=["EVENT_ID"])
    assert res.passed
    assert res.oracle_count == res.target_count == len(oracle_rows)

    # Verify nullable fields preserve NULL (not empty string)
    null_actor_rows = [r for r in target_rows if r["ACTOR_USER_ID"] is None]
    null_doc_rows = [r for r in target_rows if r["DOCUMENT_ID"] is None]
    null_cust_rows = [r for r in target_rows if r["CUSTOMER_ID"] is None]
    null_details_rows = [r for r in target_rows if r["DETAILS"] is None]
    assert len(null_actor_rows) > 0
    assert len(null_doc_rows) > 0
    assert len(null_cust_rows) > 0
    assert len(null_details_rows) > 0


def test_m_sfx_stg_audit_event_truncate_idempotency(spark, infa_config):
    """Session has Truncate target table = YES; rerunning overwrites cleanly without duplicates."""
    first = run(spark, infa_config)
    second = run(spark, infa_config)

    assert first["rows_written"] == second["rows_written"]
    target_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))
    assert len(target_rows) == second["rows_written"]


def test_m_sfx_stg_audit_event_param_override_trim_and_rejects(spark, tmp_path):
    """Verify $$LOAD_DATE parameter override, LTRIM/RTRIM, and transformation-error rejects."""
    landing = tmp_path / "landing" / "audit" / "AUDIT_EVENT"
    landing.mkdir(parents=True)
    psv = landing / "20261110.psv"
    psv.write_text(
        "\n".join([
            "99000001|500001|2000001|10001|2026-11-10 08:15:30|  DOC_VIEW  |  Trimmed details  ",
            "99000002||||2026-11-10 09:00:00|API_TOKEN|",
            "BAD_ID|500001|2000001|10001|2026-11-10 10:00:00|DOC_VIEW|Bad event id",
            "99000004|500001|2000001|10001|NOT_A_TIMESTAMP|DOC_VIEW|Bad timestamp",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(tmp_path / "landing"),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )

    metrics = run(spark, cfg)
    assert metrics["load_date"] == "20261110"
    assert metrics["rows_written"] == 2
    assert metrics["rejected_rows"] == 2

    rows = sorted(
        df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE)),
        key=lambda r: r["EVENT_ID"],
    )
    assert rows[0]["EVENT_ID"] == 99000001
    assert rows[0]["EVENT_TYPE"] == "DOC_VIEW"
    assert rows[0]["DETAILS"] == "Trimmed details"
    assert rows[1]["EVENT_ID"] == 99000002
    assert rows[1]["ACTOR_USER_ID"] is None
    assert rows[1]["DOCUMENT_ID"] is None
    assert rows[1]["CUSTOMER_ID"] is None
    assert rows[1]["DETAILS"] is None

    reject_path = Path(cfg.reject_path(REJECT_NAME))
    assert (reject_path / "_delta_log").is_dir()
    reject_rows = df_to_dicts(spark.read.format("delta").load(str(reject_path)))
    assert len(reject_rows) == 2
