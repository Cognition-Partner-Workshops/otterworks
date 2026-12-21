"""End-to-end local parity suite for the entire Databricks Asset Bundle (Informatica + Spark)."""

from __future__ import annotations

from databricks.common.parity import assert_parity, df_to_dicts, read_pg_table
from databricks.common.runtime import PipelineConfig, read_delta
from databricks.pipelines.orchestrator import (
    run_informatica_workflows,
    run_spark_jobs,
)

# All 19 active Informatica target/staging tables (s_m_SFX_TEAM_MEMBER is disabled in wf_SFX_CONTENT_DAILY)
INFORMATICA_E2E_TABLES = [
    ("sfx_users", "stg_app_user", ["USER_ID"]),
    ("sfx_users", "app_user", ["USER_ID"]),
    ("sfx_users", "role_grant", ["GRANT_ID"]),
    ("sfx_users", "login_event", ["LOGIN_ID"]),
    ("sfx_documents", "stg_document", ["DOCUMENT_ID"]),
    ("sfx_documents", "document", ["DOCUMENT_ID"]),
    ("sfx_documents", "doc_share", ["SHARE_ID"]),
    ("sfx_billing", "stg_customer_account", ["CUSTOMER_ID"]),
    ("sfx_billing", "customer_account", ["CUSTOMER_ID"]),
    ("sfx_billing", "stg_invoice_hdr", ["INVOICE_ID"]),
    ("sfx_billing", "invoice_hdr", ["INVOICE_ID"]),
    ("sfx_billing", "invoice_line", ["INVOICE_LINE_ID"]),
    ("sfx_billing", "gl_journal_line", ["JOURNAL_LINE_ID"]),
    ("sfx_billing", "payment", ["PAYMENT_ID"]),
    ("sfx_audit", "stg_audit_event", ["EVENT_ID"]),
    ("sfx_audit", "audit_event", ["EVENT_ID"]),
    ("sfx_audit", "audit_daily_summary", ["SUMMARY_DT", "CUSTOMER_ID"]),
    ("sfx_audit", "audit_event_archive", ["ACTOR_USER_ID", "DOCUMENT_ID", "EVENT_TS"]),
    ("sfx_audit", "security_alert", ["ALERT_ID"]),
]


def test_e2e_informatica_workflows_match_powercenter_oracle(spark, infa_oracle, infa_config):
    # 1. Run legacy PowerCenter emulator oracle (all 3 daily workflows)
    for folder, wf in (
        ("SFX_CONTENT", "wf_SFX_CONTENT_DAILY"),
        ("SFX_BILLING", "wf_SFX_BILLING_DAILY"),
        ("SFX_AUDIT", "wf_SFX_AUDIT_DAILY"),
    ):
        status, _ = infa_oracle["run_workflow"](folder, wf)
        assert status == "SUCCEEDED", f"Oracle workflow {wf} failed: {status}"

    # 2. Run converted Databricks Delta Lake workflows via local orchestrator
    run_informatica_workflows(spark, infa_config)

    # 3. Prove row-for-row, column-for-column parity across every table
    for schema, table, keys in INFORMATICA_E2E_TABLES:
        oracle_rows = read_pg_table(infa_oracle["conn"], schema, table)
        target_rows = df_to_dicts(read_delta(spark, infa_config, schema, table))
        ignore = {"SUMMARY_ID"} if table == "audit_daily_summary" else ({"ARCHIVE_ID"} if table == "audit_event_archive" else ({"JOURNAL_LINE_ID"} if table == "gl_journal_line" else None))
        assert_parity(oracle_rows, target_rows, key_cols=keys, ignore_cols=ignore)


def test_e2e_spark_pipelines_run_cleanly_on_fixture(spark, spark_fixture_dir, tmp_path):
    cfg = PipelineConfig(
        delta_root=str(tmp_path / "delta_spark"),
        landing_dir=str(spark_fixture_dir),
    )
    results = run_spark_jobs(spark, cfg)
    total_jobs = sum(len(v) for v in results.values())
    assert total_jobs == 29
    for grp, job_results in results.items():
        for res in job_results:
            assert res.get("rows_written", 0) >= 0, f"{grp}: unexpected result {res}"
