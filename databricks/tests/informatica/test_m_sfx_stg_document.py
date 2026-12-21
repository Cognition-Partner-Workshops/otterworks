"""Parity and behavioral tests for Informatica mapping m_SFX_STG_DOCUMENT."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.informatica.sfx_content.m_sfx_stg_document import (
    SESSION_DISABLED,
    TARGET_SCHEMA,
    TARGET_TABLE,
    run,
)


def test_m_sfx_stg_document_parity(spark, infa_oracle, infa_config):
    assert SESSION_DISABLED is False

    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_STG_DOCUMENT",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], TARGET_SCHEMA, TARGET_TABLE)
    assert len(oracle_rows) > 0

    metrics = run(spark, infa_config)
    target_df = read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE)
    target_rows = df_to_dicts(target_df)

    assert metrics["mapping"] == "m_SFX_STG_DOCUMENT"
    assert metrics["target_table"] == f"{TARGET_SCHEMA}.{TARGET_TABLE}"
    assert metrics["rows_written"] == len(oracle_rows)
    assert metrics["rejected_rows"] == 0

    assert_parity(oracle_rows, target_rows, key_cols=["DOCUMENT_ID"])

    # Verify lowercase 'draft' in landing feed was normalized via UPPER(LTRIM(RTRIM(STATUS_CD)))
    draft_rows = [r for r in target_rows if r["DOCUMENT_ID"] == 2000044]
    assert len(draft_rows) == 1
    assert draft_rows[0]["STATUS_CD"] == "DRAFT"


def test_m_sfx_stg_document_truncate_and_rerun_idempotency(spark, infa_config):
    first = run(spark, infa_config)
    first_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    second = run(spark, infa_config)
    second_rows = df_to_dicts(read_delta(spark, infa_config, TARGET_SCHEMA, TARGET_TABLE))

    assert first["rows_written"] == second["rows_written"]
    assert_parity(first_rows, second_rows, key_cols=["DOCUMENT_ID"])


def test_m_sfx_stg_document_param_override_and_null_trim_semantics(spark, tmp_path: Path):
    landing_doc_dir = tmp_path / "landing" / "documents" / "DOCUMENT"
    landing_doc_dir.mkdir(parents=True, exist_ok=True)
    psv = landing_doc_dir / "20261110.psv"
    psv.write_text(
        "9000001|300001|500001|10001|  Quarterly Report.pdf  |2026-11-10|  draft  |  PDF  \n"
        "9000002||500002|10002|No Folder Doc.md||active|MD\n",
        encoding="utf-8",
    )

    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta"),
        landing_dir=str(tmp_path / "landing"),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    metrics = run(spark, cfg)
    assert metrics["rows_written"] == 2

    rows = sorted(
        df_to_dicts(read_delta(spark, cfg, TARGET_SCHEMA, TARGET_TABLE)),
        key=lambda r: r["DOCUMENT_ID"],
    )
    assert rows[0] == {
        "DOCUMENT_ID": 9000001,
        "FOLDER_ID": 300001,
        "OWNER_USER_ID": 500001,
        "CUSTOMER_ID": 10001,
        "DOCUMENT_NAME": "Quarterly Report.pdf",
        "CREATED_DT": dt.date(2026, 11, 10),
        "STATUS_CD": "DRAFT",
        "FILE_TYPE": "PDF",
    }
    assert rows[1] == {
        "DOCUMENT_ID": 9000002,
        "FOLDER_ID": None,
        "OWNER_USER_ID": 500002,
        "CUSTOMER_ID": 10002,
        "DOCUMENT_NAME": "No Folder Doc.md",
        "CREATED_DT": None,
        "STATUS_CD": "ACTIVE",
        "FILE_TYPE": "MD",
    }
