import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "observability/migration"
MANIFEST = MIGRATION / "parity-manifest.yaml"
INVENTORY = MIGRATION / "inventory"
REQUIRED = {"id", "kind", "name", "inventory", "owner", "legacy", "tenant_scope", "target", "parity", "status",
            "evidence"}
METHOD_BY_KIND = {
    "alert": {"fires-together"},
    "recording_rule": {"value-tolerance"},
    "dashboard_panel": {"value-tolerance", "result-set-match", "content-match"},
    "log_query": {"result-set-match"},
    "trace_view": {"result-set-match"},
}


def load(path):
    return yaml.safe_load(path.read_text())


@pytest.fixture(scope="module")
def manifest():
    return load(MANIFEST)


@pytest.fixture(scope="module")
def rows(manifest):
    return {r["id"]: r for r in manifest["rows"]}


def test_manifest_is_regenerated_from_inventories():
    res = subprocess.run([sys.executable, str(MIGRATION / "build_parity_manifest.py"), "--check"],
                         check=False, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_every_alert_and_recording_rule_has_one_row(rows):
    for rule in load(INVENTORY / "alerts.yaml")["rules"]:
        kind = "alert" if rule["kind"] == "alert" else "recording_rule"
        row = rows[f"{kind}:{rule['id']}"]
        assert row["legacy"]["query"] == rule["expr"]


def test_every_dashboard_panel_and_trace_view_has_one_row(rows):
    inv = load(INVENTORY / "dashboards.yaml")
    for db in inv["dashboards"]:
        for panel in db["panels"]:
            assert f"dashboard_panel:{db['uid']}:{panel['id']}" in rows
    for view in inv["trace_views"]:
        assert f"trace_view:{view['id']}" in rows


def test_every_saved_log_query_has_one_row_and_dedupes_the_overlap(rows):
    for dash in load(INVENTORY / "logs.yaml")["queries"]["dashboards"]:
        for panel in dash["panels"]:
            row = rows[f"log_query:{dash['dashboard']['uid']}:{panel['id']}"]
            assert row["legacy"]["query"] == panel["expr"]
            if 'dataset="synthetic"' not in panel["expr"]:
                assert row["parity"]["dedupe"]["legacy_filter"] == 'job="loki.source.kubernetes.pods"'


def test_rows_are_complete_unique_and_use_the_kind_method(manifest):
    ids = [r["id"] for r in manifest["rows"]]
    assert len(ids) == len(set(ids))
    for r in manifest["rows"]:
        assert REQUIRED <= r.keys(), r["id"]
        assert r["parity"]["method"] in METHOD_BY_KIND[r["kind"]], r["id"]
        assert r["parity"]["method"] in manifest["parity_methods"], r["id"]
        assert r["status"] in manifest["statuses"], r["id"]
        assert r["target"]["phase"] == 4, r["id"]
        assert r["status"] == ("pending-target" if r["parity"]["required"] else "not-required"), r["id"]
        assert r["parity"]["required"] or r["parity"].get("reason"), r["id"]


def test_tenant_alerts_count_even_when_routed_to_null(rows):
    tenant = [r for r in rows.values() if r["kind"] == "alert"
              and r["tenant_scope"]["scope"] in {"selects-tenant", "selects-tenant-when-emitted"}]
    assert tenant and all(r["parity"]["required"] for r in tenant)
    assert any("null" in r["legacy"]["routing"] for r in tenant)


def test_summary_and_catalog(manifest):
    catalog = [s["name"] for s in json.loads((ROOT / "platform/delivery/services.json").read_text())]
    assert manifest["catalog"]["services"] == catalog
    assert manifest["summary"]["rows"] == len(manifest["rows"])
    assert manifest["soak"]["duration"] == "5m"
