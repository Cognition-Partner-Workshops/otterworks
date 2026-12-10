"""Checks metrics pipeline resource-attribute normalisation and parity view labels."""

import json
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICES_JSON = REPO_ROOT / "platform" / "delivery" / "services.json"
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
COLLECTOR_CONFIG_TMPL = CHART_DIR / "templates" / "collector-config.yaml"
COMPOSE_COLLECTOR_CFG = REPO_ROOT / "observability" / "otel" / "baseline-collector-config.yaml"
PARITY_VIEWS_SQL = REPO_ROOT / "observability" / "clickhouse" / "003_parity_views.sql"
PROMETHEUS_YML = REPO_ROOT / "observability" / "prometheus" / "prometheus.yml"

EXPECTED_CATALOG_LABELS = {
    "api-gateway": ("go", "gateway"),
    "auth-service": ("java", "backend"),
    "file-service": ("rust", "backend"),
    "document-service": ("python", "backend"),
    "collab-service": ("nodejs", "backend"),
    "notification-service": ("kotlin", "backend"),
    "search-service": ("python", "backend"),
    "analytics-service": ("scala", "backend"),
    "admin-service": ("ruby", "backend"),
    "audit-service": ("csharp", "backend"),
    "report-service": ("java", "backend"),
    "web-app": ("typescript", "frontend"),
    "admin-dashboard": ("typescript", "frontend"),
}


def test_metrics_pipeline_normalisation_processor_configured():
    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        text = path.read_text()
        for required in (
            "transform/metrics_labels:",
            "metric_statements:",
            "context: resource",
            'set(resource.attributes["service"], resource.attributes["service.name"])',
            'set(resource.attributes["namespace"], resource.attributes["k8s.namespace.name"])',
            'set(resource.attributes["instance"], resource.attributes["service.instance.id"])',
            'set(resource.attributes["instance"], resource.attributes["k8s.pod.name"])',
            'set(resource.attributes["instance"], resource.attributes["host.name"])',
            'set(resource.attributes["instance"], resource.attributes["service.name"])',
            'set(resource.attributes["language"],',
            'set(resource.attributes["tier"],',
            "processors: [memory_limiter, transform/metrics_labels, batch]",
        ):
            assert required in text, f"{path.relative_to(REPO_ROOT)} missing {required!r}"

        # Collector self-metrics also carry the legacy label set.
        telemetry_match = re.search(r"telemetry:\n(.*?)pipelines:", text, re.DOTALL)
        assert telemetry_match, f"{path.relative_to(REPO_ROOT)} missing telemetry block"
        telemetry = telemetry_match.group(1)
        for label in ("service:", "language:", "tier:", "namespace:", "instance:"):
            assert label in telemetry, f"{path.relative_to(REPO_ROOT)} telemetry.resource missing {label}"

        # metrics/clickstack wires memory_limiter -> transform/metrics_labels -> batch -> otlphttp/clickstack.
        metrics_pipeline = re.search(
            r"metrics/clickstack:\n\s+receivers: \[otlp\]\n\s+processors: \[memory_limiter, transform/metrics_labels, batch\]\n\s+exporters: \[otlphttp/clickstack\]",
            text,
        )
        assert metrics_pipeline, f"{path.relative_to(REPO_ROOT)} metrics/clickstack pipeline mismatch"


def test_all_catalog_services_mapped_for_language_and_tier():
    catalog = json.loads(SERVICES_JSON.read_text())
    catalog_names = {entry["name"] for entry in catalog}
    assert catalog_names == set(EXPECTED_CATALOG_LABELS), (
        f"Catalog services drifted: {catalog_names ^ set(EXPECTED_CATALOG_LABELS)}"
    )

    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        text = path.read_text()
        for service, (language, tier) in EXPECTED_CATALOG_LABELS.items():
            lang_pattern = re.compile(
                rf'set\(resource\.attributes\["language"\],\s*"{re.escape(language)}"\).*resource\.attributes\["service"\]\s*==\s*"{re.escape(service)}"'
            )
            tier_pattern = re.compile(
                rf'set\(resource\.attributes\["tier"\],\s*"{re.escape(tier)}"\).*resource\.attributes\["service"\]\s*==\s*"{re.escape(service)}"'
            )
            assert lang_pattern.search(text), (
                f"{path.relative_to(REPO_ROOT)} missing language={language} mapping for {service}"
            )
            assert tier_pattern.search(text), (
                f"{path.relative_to(REPO_ROOT)} missing tier={tier} mapping for {service}"
            )
        # Seed fixture service and collector itself are also mapped.
        assert 'resource.attributes["service"] == "document-service-fixture"' in text
        assert 'resource.attributes["service"] == "baseline-log-collector"' in text


def test_parity_metrics_view_exposes_legacy_labels():
    sql = PARITY_VIEWS_SQL.read_text()
    metrics_view = sql.split("CREATE OR REPLACE VIEW default.otterworks_metrics_v AS", 1)[1]
    for col in ("service", "language", "tier", "namespace", "instance"):
        matches = re.findall(rf"\bAS {col}\b", metrics_view)
        assert len(matches) == 3, (
            f"Expected {col} in all 3 UNION branches (gauge/sum/histogram) of otterworks_metrics_v, got {len(matches)}"
        )


def test_legacy_prometheus_scrape_untouched():
    prom = PROMETHEUS_YML.read_text()
    assert "metrics_path: /metrics" in prom
    for service in ("api-gateway", "auth-service", "file-service", "document-service", "web-app"):
        assert f"service: {service}" in prom
