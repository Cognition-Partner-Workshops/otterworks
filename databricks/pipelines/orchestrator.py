"""Local orchestrator executing the Databricks Asset Bundle DAGs end-to-end on local PySpark + Delta Lake."""

from __future__ import annotations

import importlib
from typing import Any

from pyspark.sql import SparkSession

from databricks.common.runtime import PipelineConfig, seed_gl_accounts

INFORMATICA_WORKFLOW_DAGS: dict[str, list[str]] = {
    "wf_SFX_CONTENT_DAILY": [
        "databricks.pipelines.informatica.sfx_content.m_sfx_stg_app_user",
        "databricks.pipelines.informatica.sfx_content.m_sfx_app_user",
        "databricks.pipelines.informatica.sfx_content.m_sfx_role_grant",
        "databricks.pipelines.informatica.sfx_content.m_sfx_login_event",
        # m_sfx_team_member is disabled in wf_SFX_CONTENT_DAILY (ISENABLED="NO")
        "databricks.pipelines.informatica.sfx_content.m_sfx_stg_document",
        "databricks.pipelines.informatica.sfx_content.m_sfx_document",
        "databricks.pipelines.informatica.sfx_content.m_sfx_doc_share",
    ],
    "wf_SFX_BILLING_DAILY": [
        "databricks.pipelines.informatica.sfx_billing.m_sfx_stg_customer_account",
        "databricks.pipelines.informatica.sfx_billing.m_sfx_customer_account",
        "databricks.pipelines.informatica.sfx_billing.m_sfx_stg_invoice_hdr",
        "databricks.pipelines.informatica.sfx_billing.m_sfx_invoice_hdr",
        "databricks.pipelines.informatica.sfx_billing.m_sfx_invoice_line",
        "databricks.pipelines.informatica.sfx_billing.m_sfx_gl_journal_line",
        "databricks.pipelines.informatica.sfx_billing.m_sfx_payment",
    ],
    "wf_SFX_AUDIT_DAILY": [
        "databricks.pipelines.informatica.sfx_audit.m_sfx_stg_audit_event",
        "databricks.pipelines.informatica.sfx_audit.m_sfx_audit_event",
        "databricks.pipelines.informatica.sfx_audit.m_sfx_audit_daily_summary",
        "databricks.pipelines.informatica.sfx_audit.m_sfx_audit_event_archive",
        "databricks.pipelines.informatica.sfx_audit.m_sfx_security_alert",
    ],
}

SPARK_DOMAIN_DAGS: dict[str, list[str]] = {
    "spark_billing_daily": [
        "databricks.pipelines.spark.billing.billing_invoice_summary_daily",
        "databricks.pipelines.spark.billing.billing_revenue_by_plan",
        "databricks.pipelines.spark.billing.billing_payment_aging",
        "databricks.pipelines.spark.billing.billing_usage_append_daily",
        "databricks.pipelines.spark.billing.billing_gl_trial_balance",
        "databricks.pipelines.spark.billing.billing_churn_score",
    ],
    "spark_documents_daily": [
        "databricks.pipelines.spark.documents.docs_storage_by_owner",
        "databricks.pipelines.spark.documents.docs_share_activity",
        "databricks.pipelines.spark.documents.docs_search_log_parse",
        "databricks.pipelines.spark.documents.docs_tag_normalize",
        "databricks.pipelines.spark.documents.docs_folder_tree_walk",
        "databricks.pipelines.spark.documents.doc_share_graph_reach",
        "databricks.pipelines.spark.documents.collab_session_sessionize",
        "databricks.pipelines.spark.documents.doc_version_diff_stats",
        "databricks.pipelines.spark.documents.file_object_binary_extract",
        "databricks.pipelines.spark.documents.lake_compaction_documents",
    ],
    "spark_documents_hourly": [
        "databricks.pipelines.spark.documents.docs_event_export_hourly",
    ],
    "spark_users_daily": [
        "databricks.pipelines.spark.users.users_active_daily",
        "databricks.pipelines.spark.users.users_team_rollup",
        "databricks.pipelines.spark.users.users_login_useragent_parse",
        "databricks.pipelines.spark.users.users_risk_score",
        "databricks.pipelines.spark.users.team_graph_components",
        "databricks.pipelines.spark.users.user_pref_json_flatten",
    ],
    "spark_audit_daily": [
        "databricks.pipelines.spark.audit.audit_daily_summary",
        "databricks.pipelines.spark.audit.audit_actor_activity_join",
        "databricks.pipelines.spark.audit.security_alert_anomaly",
        "databricks.pipelines.spark.audit.audit_archive_resort",
        "databricks.pipelines.spark.audit.compliance_flag_rules",
        "databricks.pipelines.spark.audit.lake_compaction_audit",
    ],
}


def run_informatica_workflows(
    spark: SparkSession,
    config: PipelineConfig,
    workflows: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Execute the converted Informatica workflows in PowerCenter dependency order."""
    seed_gl_accounts(spark, config)
    selected = workflows or ["wf_SFX_CONTENT_DAILY", "wf_SFX_BILLING_DAILY", "wf_SFX_AUDIT_DAILY"]
    out: dict[str, list[dict[str, Any]]] = {}
    for wf in selected:
        results: list[dict[str, Any]] = []
        for mod_path in INFORMATICA_WORKFLOW_DAGS[wf]:
            mod = importlib.import_module(mod_path)
            results.append(mod.run(spark, config))
        out[wf] = results
    return out


def run_spark_jobs(
    spark: SparkSession,
    config: PipelineConfig,
    groups: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Execute the 29 active converted Spark pipelines in dependency order."""
    selected = groups or list(SPARK_DOMAIN_DAGS.keys())
    out: dict[str, list[dict[str, Any]]] = {}
    for grp in selected:
        results: list[dict[str, Any]] = []
        for mod_path in SPARK_DOMAIN_DAGS[grp]:
            mod = importlib.import_module(mod_path)
            results.append(mod.run(spark, config))
        out[grp] = results
    return out
