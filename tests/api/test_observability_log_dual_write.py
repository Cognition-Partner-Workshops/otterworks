"""Checks Alloy -> Loki + OTLP dual-write config and collector logs pipeline parity."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
STACK_YAML = CHART_DIR / "templates" / "stack.yaml"
ALLOY_CONFIG_TMPL = CHART_DIR / "templates" / "alloy-config.yaml"
COLLECTOR_CONFIG_TMPL = CHART_DIR / "templates" / "collector-config.yaml"
COMPOSE_COLLECTOR_CFG = REPO_ROOT / "observability" / "otel" / "baseline-collector-config.yaml"


def _extract_alloy_config() -> str:
    text = ALLOY_CONFIG_TMPL.read_text()
    match = re.search(r"  config\.alloy: \|\n(.*)", text, re.DOTALL)
    assert match, "Missing baseline-log-agent config.alloy in templates/alloy-config.yaml"
    return match.group(1)


def test_alloy_deployment_rolls_on_config_change_with_persistent_positions():
    stack = STACK_YAML.read_text()
    match = re.search(r"name: baseline-log-agent\n(.*)", stack, re.DOTALL)
    assert match, "Missing baseline-log-agent Deployment in templates/stack.yaml"
    deploy = match.group(1)
    assert "checksum/alloy-config:" in deploy
    assert '"/alloy-config.yaml"' in deploy
    assert "init-alloy-data" in deploy
    assert "/var/lib/otterworks/observability-baseline/alloy-data" in deploy
    assert "emptyDir:" not in deploy


def test_alloy_preserves_legacy_loki_and_adds_otlp_dual_write():
    alloy = _extract_alloy_config()
    for required in (
        'discovery.kubernetes "pods"',
        'regex         = "loki|clickstack|baseline-log-collector|baseline-log-agent"',
        'target_label  = "k8s_namespace_name"',
        'target_label  = "k8s_pod_name"',
        'target_label  = "k8s_container_name"',
        'loki.source.kubernetes "pods"',
        "loki.write.tenant.receiver,",
        "otelcol.receiver.loki.clickhouse.receiver,",
        'loki.write "tenant"',
        'url = "http://loki:3100/loki/api/v1/push"',
        'otelcol.receiver.loki "clickhouse"',
        'otelcol.processor.attributes "alloy_source"',
        'key    = "log.source"',
        'value  = "alloy"',
        'otelcol.processor.batch "clickhouse"',
        'otelcol.exporter.otlphttp "collector"',
        'endpoint = "http://baseline-log-collector:4318"',
        "retry_on_failure {",
        "sending_queue {",
    ):
        assert required in alloy, f"baseline-log-agent config.alloy missing {required!r}"


def test_collector_logs_pipeline_maps_loki_labels_log_spec_and_source():
    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        text = path.read_text()
        for required in (
            "transform/logs_loki_labels:",
            'log.attributes["k8s.namespace.name"]',
            'log.attributes["k8s.pod.name"]',
            'log.attributes["k8s.container.name"]',
            'log.attributes["service.name"]',
            'log.attributes["service.job"]',
            'delete_key(log.attributes, "loki.attribute.labels")',
            "groupbyattrs/logs:",
            "- k8s.namespace.name",
            "- k8s.pod.name",
            "- k8s.container.name",
            "- service.name",
            "- service.job",
            "- log.source",
            "transform/logs:",
            'set(resource.attributes["log.source"], "synthetic")',
            'set(resource.attributes["log.source"], "sdk-bridge")',
            "ParseJSON(log.body)",
            'log.attributes["message"]',
            'log.attributes["request_id"]',
            'log.attributes["user_id"]',
            'log.attributes["method"]',
            'log.attributes["path"]',
            'log.attributes["status"]',
            'log.attributes["duration_ms"]',
            'log.attributes["error.type"]',
            'log.attributes["tenant_id"]',
            'log.attributes["document_id"]',
            'log.attributes["dataset"]',
            'log.attributes["signal"]',
            "log.trace_id.string",
            "log.span_id.string",
            "log.severity_text",
            "SEVERITY_NUMBER_ERROR",
            "processors: [memory_limiter, transform/logs_loki_labels, groupbyattrs/logs, transform/logs, transform/redact_share_tokens, batch/clickhouse]",
        ):
            assert required in text, f"{path.relative_to(REPO_ROOT)} missing {required!r}"


def test_collector_logs_pipeline_maps_nested_file_service_fields_with_guards():
    """Rust tracing-subscriber logs (file-service) nest event fields under fields.*."""
    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        text = path.read_text()
        for field in (
            "message",
            "service",
            "request_id",
            "user_id",
            "method",
            "path",
            "status",
            "duration_ms",
            "tenant_id",
            "document_id",
            "trace_id",
            "span_id",
        ):
            expected = (
                f'set(log.attributes["{field}"], log.cache["json"]["fields"]["{field}"]) '
                f'where log.cache["json"] != nil and IsMap(log.cache["json"]["fields"]) '
            )
            assert expected in text, f"{path.relative_to(REPO_ROOT)} missing guarded fields.{field} fallback"
            assert f'log.attributes["{field}"] == nil' in text


def test_collector_metrics_and_traces_pipelines_preserved():
    """Keep PR #3730's metrics pipeline and the traces pipeline intact."""
    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        text = path.read_text()
        metrics_pattern = (
            r"metrics/clickstack:\n\s+receivers: \[otlp\]\n\s+"
            r"processors: \[memory_limiter, transform/metrics_labels, batch\]\n\s+"
            r"exporters: \[otlphttp/clickstack\]"
        )
        traces_pattern = (
            r"traces/clickstack:\n\s+receivers: \[otlp\]\n\s+"
            r"processors: \[memory_limiter, transform/redact_share_tokens, batch/clickhouse\]\n\s+"
            r"exporters: \[otlphttp/clickstack\]"
        )
        assert re.search(metrics_pattern, text), f"{path.relative_to(REPO_ROOT)} modified metrics/clickstack pipeline"
        assert re.search(traces_pattern, text), f"{path.relative_to(REPO_ROOT)} modified traces/clickstack pipeline"


def test_clickstack_logs_and_traces_have_a_larger_bounded_batch():
    batch_pattern = (
        r"batch/clickhouse:\n\s+timeout: 20s\n\s+"
        r"send_batch_size: 1024\n\s+send_batch_max_size: 1024\b"
    )
    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        assert re.search(batch_pattern, path.read_text()), f"{path.relative_to(REPO_ROOT)} missing ClickHouse batch settings"
