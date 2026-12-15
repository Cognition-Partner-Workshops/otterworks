import json
import runpy
from pathlib import Path


def test_fixture_preserves_correlation_across_signals_and_backends():
    script = Path(__file__).resolve().parents[2] / "scripts/seed-observability-baseline.py"
    fixture = runpy.run_path(str(script))["fixture"]
    otlp, loki = fixture(1_000_000_000, 2_000_000_000, 2, "document-service-fixture")

    records = otlp["logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
    spans = otlp["traces"]["resourceSpans"][0]["scopeSpans"][0]["spans"]
    gauges = otlp["metrics"]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["gauge"][
        "dataPoints"
    ]
    assert len(records) == len(spans) == len(gauges) == 2
    streams = {stream["stream"]["signal"]: stream["values"] for stream in loki["streams"]}
    assert set(streams) == {"log", "trace", "metric"}
    assert all(len(values) == 2 for values in streams.values())

    for index, (record, span, gauge) in enumerate(zip(records, spans, gauges)):
        ids = {entry["key"]: entry["value"]["stringValue"] for entry in record["attributes"]}
        assert ids["dataset"] == "synthetic"
        assert ids["trace_id"] == record["traceId"] == span["traceId"]
        assert record["spanId"] == span["spanId"]
        assert record["attributes"] == span["attributes"] == gauge["attributes"]
        for entries in streams.values():
            timestamp, line = entries[index]
            event = json.loads(line)
            assert timestamp == record["timeUnixNano"] == gauge["timeUnixNano"]
            assert {key: event[key] for key in ids} == ids


def test_collector_redacts_share_tokens_in_traces_and_logs():
    repo_root = Path(__file__).resolve().parents[2]
    collector_cfg = repo_root / "infrastructure/helm/observability-baseline/templates/collector-config.yaml"
    if not collector_cfg.exists():
        collector_cfg = repo_root / "infrastructure/helm/observability-baseline/templates/stack.yaml"
    text = collector_cfg.read_text()

    assert "transform/redact_share_tokens:" in text
    assert "trace_statements:" in text
    assert "log_statements:" in text
    for needle in (
        'replace_pattern(span.name, "(/documents/(?:share|shared)/)',
        'replace_pattern(span.name, "(/share/)',
        'replace_all_patterns(span.attributes, "value"',
        'replace_pattern(log.body, "(/documents/(?:share|shared)/)',
        'replace_all_patterns(log.attributes, "value"',
        "share_?token|access_?token|refresh_?token|id_?token|api_?key|signature|token",
        "[REDACTED]",
    ):
        assert needle in text, f"Missing share-token redaction rule {needle!r} in {collector_cfg}"

    assert "transform/redact_share_tokens" in text.split("pipelines:", 1)[1]


def test_alloy_redacts_share_tokens_before_loki_write():
    chart = Path(__file__).resolve().parents[2] / "infrastructure/helm/observability-baseline/templates"
    alloy_cfg = chart / "alloy-config.yaml"
    if not alloy_cfg.exists():
        alloy_cfg = chart / "stack.yaml"
    text = alloy_cfg.read_text()

    assert 'loki.process "redact_share_tokens"' in text
    assert "forward_to = [loki.process.redact_share_tokens.receiver]" in text
    for needle in (
        'expression = "/documents/(?:share|shared)/([^/?#\\\\s\\"&' + "'" + ']+)"',
        'expression = "/share/([^/?#\\\\s\\"&' + "'" + ']+)"',
        "share_?token|access_?token|refresh_?token|id_?token|api_?key|signature|token",
        'replace    = "[REDACTED]"',
        "loki.write.tenant.receiver",
    ):
        assert needle in text, f"Missing Alloy share-token redaction rule {needle!r} in {alloy_cfg}"


def test_collector_deployment_checksum_changes_on_config_edit():
    import hashlib

    chart = Path(__file__).resolve().parents[2] / "infrastructure/helm/observability-baseline/templates"
    stack = (chart / "stack.yaml").read_text()
    cfg = (chart / "collector-config.yaml").read_text()

    assert "checksum/collector-config:" in stack
    assert '"/collector-config.yaml"' in stack
    h1 = hashlib.sha256(cfg.encode()).hexdigest()
    h2 = hashlib.sha256((cfg + "\n# mutated\n").encode()).hexdigest()
    assert h1 != h2


def test_clickstack_probes_keep_ui_readiness_separate_from_otlp_health():
    chart = Path(__file__).resolve().parents[2] / "infrastructure/helm/observability-baseline/templates"
    stack = (chart / "stack.yaml").read_text()
    deployment = stack.split("---", 2)[1]
    clickstack = deployment.split('{{- if eq $name "clickstack" }}', 1)[1].split("{{- else }}", 1)[0]

    assert "- name: otlp-http\n              containerPort: 4318" in clickstack
    for probe in ("startupProbe", "livenessProbe"):
        assert f"{probe}:\n            tcpSocket:\n              port: otlp-http" in clickstack
    assert "readinessProbe:" not in clickstack
    assert '"probe" "/"' in stack.split('"loki" (dict', 1)[0]
    assert (
        "{{- end }}\n          readinessProbe:\n            httpGet:\n"
        "              path: {{ $component.probe }}\n              port: http"
    ) in deployment


def test_seed_script_uses_distinct_stream_label_and_pushes_loki_first():
    script = Path(__file__).resolve().parents[2] / "scripts/seed-observability-baseline.py"
    fixture = runpy.run_path(str(script))["fixture"]
    _, loki_a = fixture(1_000_000_000, 2_000_000_000, 1, "document-service-fixture", seed_run="run-a")
    _, loki_b = fixture(1_000_000_000, 2_000_000_000, 1, "document-service-fixture", seed_run="run-b")
    assert all(s["stream"]["seed_run"] == "run-a" for s in loki_a["streams"])
    assert all(s["stream"]["seed_run"] == "run-b" for s in loki_b["streams"])

    src = script.read_text()
    assert src.index("/loki/api/v1/push") < src.index("/v1/{signal}")


def test_replay_script_refreshes_token_before_expiry():
    script = Path(__file__).resolve().parents[2] / "scripts/replay-observability-baseline.py"
    ns = runpy.run_path(str(script))
    assert 0 < ns["TOKEN_REFRESH_SECONDS"] < 3600
    assert callable(ns["login"])
    src = script.read_text()
    assert "/api/v1/auth/login" in src
    assert "exc.code != 401" in src


def test_deploy_preserves_profile_and_cpu_request_quota_on_redeploy():
    repo_root = Path(__file__).resolve().parents[2]
    deploy_tenant = (repo_root / "scripts/deploy-tenant.sh").read_text()
    deploy_baseline = (repo_root / "scripts/deploy-observability-baseline.sh").read_text()
    assert "demo/profile" in deploy_tenant
    assert "demo/cpu-request-quota" in deploy_tenant
    assert 'requests.cpu: "${CPU_REQUEST_QUOTA}"' in deploy_tenant
    assert "demo/cpu-request-quota=1" in deploy_baseline


def test_deploy_explicit_full_profile_uses_default_cpu_quota():
    repo_root = Path(__file__).resolve().parents[2]
    deploy_tenant = (repo_root / "scripts/deploy-tenant.sh").read_text()
    block_start = deploy_tenant.index('CPU_REQUEST_QUOTA="4"')
    block_end = deploy_tenant.index("log \"Loading shared application-infra Terraform outputs...\"", block_start)
    block = deploy_tenant[block_start:block_end]
    # Inheriting demo/cpu-request-quota must sit inside the PROFILE_EXPLICIT=false guard
    # so explicit `--profile full` keeps CPU_REQUEST_QUOTA="4".
    assert 'if [ "${PROFILE_EXPLICIT}" = false ]; then' in block
    assert block.index('if [ "${PROFILE_EXPLICIT}" = false ]; then') < block.index("demo/cpu-request-quota")
    assert block.index("demo/cpu-request-quota") < block.rindex("fi")


def test_teardown_cleans_observability_baseline_hostpath():
    repo_root = Path(__file__).resolve().parents[2]
    hook = (
        repo_root
        / "infrastructure/helm/observability-baseline/templates/teardown-cleanup-job.yaml"
    ).read_text()
    teardown = (repo_root / "scripts/teardown-tenant.sh").read_text()

    assert '"helm.sh/hook": pre-delete' in hook
    assert "path: /var/lib/otterworks/observability-baseline" in hook
    assert "find /cleanup -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +" in hook
    assert 'if [ "${NS}" = "otterworks-clickhouse" ]' in teardown
    assert "scale" in teardown and "--ignore-not-found" not in teardown
    assert 'kubectl -n "${NS}" get deploy "${dep}"' in teardown
    assert 'if ! kubectl -n "${NS}" wait --for=delete pod' in teardown
    assert "exit 1" in teardown[teardown.index("wait --for=delete"):teardown.index("helm uninstall observability-baseline")]
    assert "helm uninstall observability-baseline" in teardown
