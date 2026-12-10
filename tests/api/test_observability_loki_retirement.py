"""Verifies post-rollback retirement of tenant Loki and legacy alert routes."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
VALUES_YAML = CHART_DIR / "values.yaml"
STACK_YAML = CHART_DIR / "templates" / "stack.yaml"
ALLOY_CONFIG_TMPL = CHART_DIR / "templates" / "alloy-config.yaml"
GRAFANA_YAML = CHART_DIR / "templates" / "grafana.yaml"
DOC_TENANT_VALUES = REPO_ROOT / "infrastructure" / "helm" / "tenant-values" / "clickhouse" / "document-service.yaml"
DEPLOY_SCRIPT = REPO_ROOT / "scripts" / "deploy-observability-baseline.sh"
TTL_SQL = CHART_DIR / "files" / "clickhouse" / "001_retention_ttls.sql"
RETIRE_RUNBOOK = REPO_ROOT / "observability" / "migration" / "retire-loki-and-legacy-alerts.md"


def test_loki_retired_by_default_in_values():
    values = VALUES_YAML.read_text()
    assert re.search(r"^loki:\n(?:  #.*\n)*  enabled:\s*false\b", values, re.MULTILINE), (
        "values.yaml must default loki.enabled to false for post-rollback retirement"
    )
    assert "lokiImage: grafana/loki:3.6.4@sha256:" in values, (
        "Keep lokiImage pinned for emergency rollback when --set loki.enabled=true"
    )


def test_stack_and_grafana_gate_loki_resources():
    stack = STACK_YAML.read_text()
    assert "$lokiEnabled := and .Values.loki .Values.loki.enabled" in stack
    assert 'set $components "loki"' in stack
    assert re.search(r"\{\{- if \$lokiEnabled \}\}\n---\napiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: baseline-loki", stack)

    grafana = GRAFANA_YAML.read_text()
    assert grafana.lstrip().startswith("{{- if and .Values.loki .Values.loki.enabled }}")
    assert grafana.rstrip().endswith("{{- end }}")


def test_alloy_forwards_to_clickhouse_only_when_loki_disabled():
    alloy = ALLOY_CONFIG_TMPL.read_text()
    assert "$lokiEnabled := and .Values.loki .Values.loki.enabled" in alloy
    assert re.search(
        r"\{\{- if \$lokiEnabled \}\}\n\s+loki\.write\.tenant\.receiver,\n\{\{- end \}\}\n\s+otelcol\.receiver\.loki\.clickhouse\.receiver,",
        alloy,
    )
    assert re.search(
        r"\{\{- if \$lokiEnabled \}\}\n\n\s+loki\.write \"tenant\" \{[\s\S]*?\}\n\{\{- end \}\}",
        alloy,
    )


def test_clickhouse_document_service_disables_legacy_prometheus_alerts():
    doc_values = DOC_TENANT_VALUES.read_text()
    assert re.search(r"monitoring:\n(?:  #.*\n)*  rules:\n    enabled:\s*false\b", doc_values)
    assert re.search(r"  dashboard:\n    enabled:\s*false\b", doc_values)


def test_deploy_script_skips_loki_registration_unless_opted_in():
    script = DEPLOY_SCRIPT.read_text()
    assert 'ENABLE_LEGACY_LOKI:-false' in script
    assert "--set loki.enabled=true" in script
    assert re.search(r'if \[ "\$\{ENABLE_LEGACY_LOKI:-false\}" = "true" \]; then[\s\S]*register-observability-loki\.py', script)


def test_clickhouse_30_day_ttl_preserved_and_runbook_present():
    ttl = TTL_SQL.read_text()
    assert "toIntervalDay(30)" in ttl
    runbook = RETIRE_RUNBOOK.read_text()
    assert "helm upgrade observability-baseline infrastructure/helm/observability-baseline" in runbook
    assert "--set loki.enabled=true" in runbook
