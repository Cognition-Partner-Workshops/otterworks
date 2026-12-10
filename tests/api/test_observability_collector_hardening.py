"""Checks dual-write hardening, resource budgets, and offline compose parity for baseline-log-collector."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
VALUES_YAML = CHART_DIR / "values.yaml"
STACK_YAML = CHART_DIR / "templates" / "stack.yaml"
COLLECTOR_CONFIG_TMPL = CHART_DIR / "templates" / "collector-config.yaml"
COMPOSE_COLLECTOR_CFG = REPO_ROOT / "observability" / "otel" / "baseline-collector-config.yaml"
COMPOSE_FILE = REPO_ROOT / "docker-compose.observability-migration.yml"


def _extract_value(text: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}:\s*(\S+)\s*$", text, re.MULTILINE)
    assert match, f"Missing {key} in values.yaml"
    return match.group(1)


def test_collector_config_hardening_invariants():
    for path in (COLLECTOR_CONFIG_TMPL, COMPOSE_COLLECTOR_CFG):
        text = path.read_text()
        for required in (
            "health_check:",
            "endpoint: 0.0.0.0:13133",
            "file_storage/clickstack:",
            "directory: /var/lib/otelcol/queue/clickstack",
            "on_rebound: true",
            "endpoint: 0.0.0.0:4318",
            "memory_limiter:",
            "limit_mib: 180",
            "spike_limit_mib: 45",
            "send_batch_size: 512",
            "send_batch_max_size: 1024",
            "otlphttp/clickstack:",
            "retry_on_failure:",
            "max_elapsed_time: 300s",
            "sending_queue:",
            "queue_size: 2048",
            "block_on_overflow: false",
            "storage: file_storage/clickstack",
            "level: detailed",
            "protocol: http/protobuf",
            "endpoint: http://clickstack:4318",
            "logs/clickstack:",
            "metrics/clickstack:",
            "traces/clickstack:",
        ):
            assert required in text, f"{path.relative_to(REPO_ROOT)} missing {required!r}"


def test_chart_supports_isolated_phase3_legacy_exporter():
    tmpl = COLLECTOR_CONFIG_TMPL.read_text()
    for required in (
        "file_storage/legacy:",
        "directory: /var/lib/otelcol/queue/legacy",
        "otlphttp/legacy:",
        "storage: file_storage/legacy",
        "{{ $sig }}/legacy:",
    ):
        assert required in tmpl, f"templates/collector-config.yaml missing phase 3 hook {required!r}"


def test_chart_renders_no_pvc_pv_or_storageclass():
    """Hosted cluster has no StorageClass; chart must not declare PVC, PV, or StorageClass."""
    forbidden = re.compile(
        r"^\s*kind:\s*(PersistentVolumeClaim|PersistentVolume|StorageClass)\b",
        re.MULTILINE,
    )
    for tmpl in sorted((CHART_DIR / "templates").glob("*.yaml")):
        text = tmpl.read_text()
        assert not forbidden.search(text), f"{tmpl.name} declares forbidden storage kind"
        assert "persistentVolumeClaim:" not in text, f"{tmpl.name} references persistentVolumeClaim"


def test_chart_collector_budget_endpoint_and_security():
    stack = STACK_YAML.read_text()
    values = VALUES_YAML.read_text()
    assert "queueHostPath: /var/lib/otterworks/observability-baseline/collector-queue" in values
    assert "path: {{ (and .Values.collector .Values.collector.queueHostPath) | default \"/var/lib/otterworks/observability-baseline/collector-queue\" }}" in stack
    assert "type: DirectoryOrCreate" in stack
    assert "name: init-queue-dir" in stack
    assert "chown -R 10001:10001 /var/lib/otelcol/queue" in stack
    assert "requests: {cpu: 10m, memory: 32Mi}" in stack
    assert "limits: {cpu: 100m, memory: 128Mi}" in stack
    assert "requests: {cpu: 30m, memory: 128Mi}" in stack
    assert "limits: {cpu: 300m, memory: 256Mi}" in stack
    assert "checksum/collector-config:" in stack
    assert "runAsNonRoot: true" in stack
    assert "runAsUser: 10001" in stack
    assert "runAsGroup: 10001" in stack
    assert "readOnlyRootFilesystem: true" in stack
    assert "allowPrivilegeEscalation: false" in stack
    assert "automountServiceAccountToken: false" in stack
    assert "mountPath: /var/lib/otelcol/queue" in stack
    # Service endpoint must remain baseline-log-collector:4318 (ClusterIP)
    svc_match = re.search(
        r"kind: Service\nmetadata:\n  name: baseline-log-collector\n.*?ports:\n    - name: otlp-http\n      port: 4318",
        stack,
        re.DOTALL,
    )
    assert svc_match, "Service/baseline-log-collector must expose port 4318"


def test_compose_mirrors_pinned_digests_and_hardened_collector():
    values = VALUES_YAML.read_text()
    clickstack_img = _extract_value(values, "clickstackImage")
    collector_img = _extract_value(values, "collectorImage")

    compose = COMPOSE_FILE.read_text()
    assert f"image: {clickstack_img}" in compose
    assert f"image: {collector_img}" in compose
    assert 'user: "10001:10001"' in compose
    assert "read_only: true" in compose
    assert "no-new-privileges:true" in compose
    assert "ALL" in compose
    assert "./observability/otel/baseline-collector-config.yaml:/etc/tenant-collector/collector.yaml:ro" in compose
    assert "collector_queue:/var/lib/otelcol/queue" in compose


def test_compose_binds_published_ports_to_loopback():
    compose = COMPOSE_FILE.read_text()
    port_mappings = []
    in_ports = False
    for line in compose.splitlines():
        if re.match(r"^\s+ports:\s*$", line):
            in_ports = True
            continue
        if in_ports:
            m = re.match(r'^\s+-\s*"?([^"#\s]+)"?\s*$', line)
            if m:
                port_mappings.append(m.group(1))
            elif line.strip():
                in_ports = False
    assert port_mappings, "Expected published port mappings in compose file"
    for mapping in port_mappings:
        assert mapping.startswith("127.0.0.1:"), f"Compose port must bind to 127.0.0.1, got {mapping!r}"
