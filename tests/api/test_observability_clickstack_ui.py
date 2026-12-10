"""Checks ClickStack UI declarative configs, webhook sink parity, and Helm/compose wiring."""

import importlib.util
import json
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
CLICKSTACK_DIR = REPO_ROOT / "observability" / "clickstack"
CHART_DIR = REPO_ROOT / "infrastructure" / "helm" / "observability-baseline"
COMPOSE_FILE = REPO_ROOT / "docker-compose.observability-migration.yml"
PROVISION_SCRIPT = REPO_ROOT / "scripts" / "provision-clickstack-ui.py"
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify-clickstack-roundtrip.py"
SEED_SCRIPT = REPO_ROOT / "scripts" / "seed-observability-baseline.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _load_provisioner():
    return _load_module("provision_clickstack_ui", PROVISION_SCRIPT)


def test_webhook_sink_script_synced_between_repo_and_chart():
    repo_sink = (CLICKSTACK_DIR / "webhook-sink" / "server.js").read_text()
    chart_sink = (CHART_DIR / "files" / "clickstack" / "webhook-sink-server.js").read_text()
    assert repo_sink == chart_sink
    assert "/healthz" in repo_sink
    assert "/events" in repo_sink
    assert "paging: false" in repo_sink


def test_declarative_clickstack_specs_are_valid_and_non_paging():
    webhooks = [json.loads(p.read_text()) for p in sorted((CLICKSTACK_DIR / "webhooks").glob("*.json"))]
    assert webhooks, "Expected at least one webhook spec"
    webhook_names = {w["name"] for w in webhooks}
    for w in webhooks:
        assert w["service"] == "generic"
        assert "${ALERT_WEBHOOK_URL}" in w["url"]

    dashboards = [json.loads(p.read_text()) for p in sorted((CLICKSTACK_DIR / "dashboards").glob("*.json"))]
    assert dashboards, "Expected at least one dashboard spec"
    tile_refs = set()
    for d in dashboards:
        assert d["name"]
        assert d["tiles"]
        for t in d["tiles"]:
            tile_refs.add(f"$tile:{d['name']}:{t['name']}")
            assert t["config"]["sourceId"].startswith("$source:")

    alerts = []
    for p in sorted((CLICKSTACK_DIR / "alerts").glob("*.json")):
        loaded = json.loads(p.read_text())
        alerts.extend(loaded if isinstance(loaded, list) else [loaded])
    assert alerts, "Expected at least one shadow alert spec"
    for a in alerts:
        assert a["channel"]["type"] == "webhook"
        wh_ref = a["channel"]["webhookId"]
        assert wh_ref.startswith("$webhook:")
        assert wh_ref.split(":", 1)[1] in webhook_names
        if a["source"] == "tile":
            assert a["tileId"] in tile_refs
        assert "non-paging" in a.get("tags", [])


def test_placeholder_resolution_maps_symbolic_refs_to_ids():
    prov = _load_provisioner()
    resolved = prov.resolve_placeholders(
        {
            "sourceId": "$source:Logs",
            "dashboardId": "$dashboard:Main",
            "tileId": "$tile:Main:Errors",
            "webhookId": "$webhook:Sink",
            "url": "${ALERT_WEBHOOK_URL}",
        },
        sources_by_name={"Logs": {"id": "src-1"}},
        dashboards_by_name={"Main": {"id": "dash-1", "tiles": [{"name": "Errors", "id": "tile-1"}]}},
        webhooks_by_name={"Sink": {"id": "wh-1"}},
        webhook_url="http://alert-webhook-sink:8090/webhook",
    )
    assert resolved == {
        "sourceId": "src-1",
        "dashboardId": "dash-1",
        "tileId": "tile-1",
        "webhookId": "wh-1",
        "url": "http://alert-webhook-sink:8090/webhook",
    }


def test_compose_and_chart_wire_webhook_allowlist_and_non_paging_sink():
    compose = COMPOSE_FILE.read_text()
    assert "WEBHOOK_HOSTNAME_ALLOWLIST:" in compose
    assert "alert-webhook-sink:" in compose
    assert "./observability/clickstack/webhook-sink/server.js:/etc/webhook-sink/server.js:ro" in compose

    values = (CHART_DIR / "values.yaml").read_text()
    assert "webhookHostnameAllowlist:" in values
    assert re.search(r"alertSink:\n(?:\s*#.*\n)*\s*enabled:\s*false\b", values), (
        "alertSink must default to disabled to preserve the 500m observability CPU subtotal"
    )

    stack = (CHART_DIR / "templates" / "stack.yaml").read_text()
    assert "name: WEBHOOK_HOSTNAME_ALLOWLIST" in stack

    sink_tmpl = (CHART_DIR / "templates" / "alert-sink.yaml").read_text()
    assert "type: ClusterIP" in sink_tmpl
    assert "LoadBalancer" not in sink_tmpl
    assert "PersistentVolumeClaim" not in sink_tmpl
    assert "runAsNonRoot: true" in sink_tmpl
    assert "readOnlyRootFilesystem: true" in sink_tmpl
    assert "image: {{ .Values.clickstackImage }}" in sink_tmpl


def test_roundtrip_fixture_window_stays_within_open_utc_minute():
    verify = _load_module("verify_clickstack_roundtrip", VERIFY_SCRIPT)
    seed = _load_module("seed_observability_baseline", SEED_SCRIPT)
    base_minute = 1_796_938_080 * 10**9  # 2026-12-10T21:28:00Z
    for offset_sec in (0, 1, 5, 11, 34, 51):
        now_ns = base_minute + offset_sec * 10**9 + 409_756_897
        start_ns, stop_ns = verify.fixture_window_ns(now_ns, points=5)
        otlp, _ = seed.fixture(start_ns, stop_ns, 5, "document-service-fixture")
        log_records = otlp["logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
        assert len(log_records) == 5
        for record in log_records:
            ts = int(record["timeUnixNano"])
            assert base_minute <= ts < base_minute + 60 * 10**9, (
                f"offset_sec={offset_sec}: timestamp {ts} fell outside open UTC minute"
            )

