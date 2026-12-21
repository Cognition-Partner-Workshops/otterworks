"""Parity and behavioral tests for Informatica mapping m_SFX_DOC_SHARE."""

from __future__ import annotations

from pathlib import Path

from pyspark.sql.types import DateType, LongType, StringType, StructField, StructType

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta, write_delta
from databricks.pipelines.informatica.sfx_content import m_sfx_doc_share

ROLE_GRANT_SCHEMA = StructType([
    StructField("GRANT_ID", LongType(), False),
    StructField("USER_ID", LongType(), True),
    StructField("ROLE_CD", StringType(), True),
    StructField("GRANTED_DT", DateType(), True),
])


def _seed_role_grant_from_oracle(spark, config: PipelineConfig, conn) -> None:
    rows = read_pg_table(conn, "sfx_users", "role_grant")
    ordered = [
        (r["GRANT_ID"], r["USER_ID"], r["ROLE_CD"], r["GRANTED_DT"])
        for r in sorted(rows, key=lambda x: x["GRANT_ID"])
    ]
    df = spark.createDataFrame(ordered, ROLE_GRANT_SCHEMA)
    write_delta(df, config, "sfx_users", "role_grant", mode="overwrite")


def test_m_sfx_doc_share_parity_against_oracle(spark, infa_oracle, infa_config):
    # Run upstream dependencies + m_SFX_DOC_SHARE in the PowerCenter emulator oracle
    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_STG_APP_USER,m_SFX_APP_USER,m_SFX_ROLE_GRANT,m_SFX_STG_DOCUMENT,m_SFX_DOCUMENT,m_SFX_DOC_SHARE",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_documents", "doc_share")
    assert len(oracle_rows) > 0

    # Seed upstream lookup table SFX_USERS.ROLE_GRANT into Delta from oracle PG
    _seed_role_grant_from_oracle(spark, infa_config, infa_oracle["conn"])

    metrics = m_sfx_doc_share.run(spark, infa_config)
    assert metrics["mapping"] == "m_SFX_DOC_SHARE"
    assert metrics["target_table"] == "sfx_documents.doc_share"
    assert metrics["rejected_rows"] == 0
    assert metrics["session_disabled"] is False

    target_rows = df_to_dicts(read_delta(spark, infa_config, "sfx_documents", "doc_share"))
    res = assert_parity(oracle_rows, target_rows, key_cols=["SHARE_ID"])
    assert res.passed
    assert res.oracle_count == res.target_count == metrics["rows_written"]


def test_m_sfx_doc_share_rerun_idempotency_and_upsert(spark, infa_oracle, infa_config, tmp_path):
    infa_oracle["run_workflow"](
        "SFX_CONTENT",
        "wf_SFX_CONTENT_DAILY",
        mappings="m_SFX_STG_APP_USER,m_SFX_APP_USER,m_SFX_ROLE_GRANT,m_SFX_STG_DOCUMENT,m_SFX_DOCUMENT,m_SFX_DOC_SHARE",
    )
    oracle_rows = read_pg_table(infa_oracle["conn"], "sfx_documents", "doc_share")
    _seed_role_grant_from_oracle(spark, infa_config, infa_oracle["conn"])

    # First run + identical rerun must be idempotent
    m_sfx_doc_share.run(spark, infa_config)
    m_sfx_doc_share.run(spark, infa_config)
    after_rerun = df_to_dicts(read_delta(spark, infa_config, "sfx_documents", "doc_share"))
    assert_parity(oracle_rows, after_rerun, key_cols=["SHARE_ID"])

    # Second batch via $$LOAD_DATE parameter override: update existing SHARE_ID + insert new SHARE_ID + reject NULL PK
    custom_landing = tmp_path / "custom_landing"
    share_dir = custom_landing / "documents" / "DOC_SHARE"
    share_dir.mkdir(parents=True)
    # 500023 has ADMIN role -> OWNER; 500010 has EDITOR role -> VIEW upgrades to EDIT; 999999 has no role -> COMMENT stays COMMENT
    (share_dir / "20261110.psv").write_text(
        "4400001|2000001|500023| view |2026-11-10\n"
        "4499998|2000001|500010|view|2026-11-10\n"
        "4499999|2000001|999999| comment |2026-11-10\n"
        "|2000001|500001|VIEW|2026-11-10\n",
        encoding="utf-8",
    )

    cfg_day2 = PipelineConfig(
        delta_root=infa_config.delta_root,
        landing_dir=str(custom_landing),
        load_date="20261109",
        params={"$$LOAD_DATE": "20261110"},
    )
    metrics_day2 = m_sfx_doc_share.run(spark, cfg_day2)
    assert metrics_day2["load_date"] == "20261110"
    assert metrics_day2["rows_written"] == 3
    assert metrics_day2["rejected_rows"] == 1

    final_rows = {
        r["SHARE_ID"]: r
        for r in df_to_dicts(read_delta(spark, cfg_day2, "sfx_documents", "doc_share"))
    }
    assert len(final_rows) == len(oracle_rows) + 2
    assert final_rows[4400001]["ACCESS_LEVEL"] == "OWNER"
    assert final_rows[4499998]["ACCESS_LEVEL"] == "EDIT"
    assert final_rows[4499999]["ACCESS_LEVEL"] == "COMMENT"
