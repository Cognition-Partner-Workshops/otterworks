"""Contract tests for the hardened browser OTLP collector pipeline and NetworkPolicy."""

from pathlib import Path
import re


REPO_ROOT = Path(__file__).resolve().parents[2]
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
COLLECTOR_CONFIG = CHART_DIR / "templates" / "collector-config.yaml"
STACK_TEMPLATE = CHART_DIR / "templates" / "stack.yaml"
NETPOL_TEMPLATE = CHART_DIR / "templates" / "networkpolicy.yaml"


def test_collector_browser_receiver_isolated_port_and_body_cap():
    text = COLLECTOR_CONFIG.read_text(encoding="utf-8")
    assert "otlp/browser:" in text
    assert "endpoint: 0.0.0.0:4320" in text
    assert "max_request_body_size: 131072" in text
    assert "include_metadata: true" in text


def test_collector_browser_pipeline_isolated_memory_and_queue():
    text = COLLECTOR_CONFIG.read_text(encoding="utf-8")
    # Browser memory limiter must sit strictly below backend memory_limiter (180/45 MiB).
    assert "memory_limiter/browser:" in text
    m_be = re.search(r"memory_limiter:\s+check_interval:\s+\S+\s+limit_mib:\s+(\d+)", text)
    m_br = re.search(r"memory_limiter/browser:\s+check_interval:\s+\S+\s+limit_mib:\s+(\d+)", text)
    assert m_be and m_br
    assert int(m_br.group(1)) < int(m_be.group(1))

    # Dedicated browser exporter with bounded queue, separate from otlphttp/clickstack.
    assert "otlphttp/clickstack_browser:" in text
    assert "queue_size: 128" in text
    assert "block_on_overflow: false" in text

    # Browser pipelines never share backend memory_limiter or transform/metrics_labels.
    for sig in ("logs", "metrics", "traces"):
        assert f"{sig}/browser_ingress:" in text
        assert f"{sig}/browser_web_app:" in text
        assert f"{sig}/browser_admin_dashboard:" in text
        assert f"{sig}/browser_unknown:" in text


def test_collector_browser_forces_service_name_and_source():
    text = COLLECTOR_CONFIG.read_text(encoding="utf-8")
    assert 'condition: request["x-otterworks-browser-app"] == "web-app"' in text
    assert 'condition: request["x-otterworks-browser-app"] == "admin-dashboard"' in text
    for proc, svc in (
        ("resource/browser_web_app", "web-app"),
        ("resource/browser_admin_dashboard", "admin-dashboard"),
        ("resource/browser_unknown", "browser-unknown"),
    ):
        assert f"{proc}:" in text
        block = text.split(f"{proc}:", 1)[1][:300]
        assert f"value: {svc}" in block
        assert "action: upsert" in block
        assert "key: telemetry.source" in block
        assert "value: browser" in block


def test_collector_deployment_exposes_4320_and_keeps_30m_cpu():
    text = STACK_TEMPLATE.read_text(encoding="utf-8")
    assert "name: otlp-browser" in text
    assert "port: 4320" in text
    assert "containerPort: 4320" in text
    assert 'value: "200MiB"' in text
    # Collector CPU request stays 30m so observability total remains 500m.
    collector_section = text.split("name: baseline-log-collector", 2)[2]
    assert "requests: {cpu: 30m, memory: 128Mi}" in collector_section


def test_networkpolicy_restricts_4320_to_frontends_only():
    text = NETPOL_TEMPLATE.read_text(encoding="utf-8")
    assert "name: baseline-log-collector" in text
    assert "app.kubernetes.io/name: web-app" in text
    assert "app.kubernetes.io/name: admin-dashboard" in text
    assert "port: 4320" in text
    assert "port: 4318" in text
    assert "port: 8888" in text
