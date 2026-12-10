import json
import shutil
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
INVENTORY_PATH = REPO_ROOT / "observability/migration/inventory/dashboards.yaml"


def _load_yaml(path: Path):
    try:
        import yaml

        return yaml.safe_load(path.read_text())
    except ModuleNotFoundError:
        pass

    for cmd in (
        ["/usr/bin/python3", "-c", "import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))", str(path)],
        ["ruby", "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.safe_load(File.read(ARGV[0])))", str(path)],
    ):
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                return json.loads(res.stdout)
    raise RuntimeError(f"No YAML parser available to load {path}")


def _load_inventory():
    assert INVENTORY_PATH.is_file(), f"Missing inventory file: {INVENTORY_PATH}"
    return _load_yaml(INVENTORY_PATH)


def _load_git_dashboards():
    dashboards = {}

    baseline_cm = _load_yaml(
        REPO_ROOT / "infrastructure/helm/observability-baseline/templates/grafana.yaml"
    )
    for raw_json in baseline_cm["data"].values():
        parsed = json.loads(raw_json)
        dashboards[parsed["uid"]] = parsed

    for path in sorted((REPO_ROOT / "observability/grafana/dashboards").glob("*.json")):
        parsed = json.loads(path.read_text())
        dashboards[parsed["uid"]] = parsed

    return dashboards


def test_every_git_dashboard_and_panel_is_cataloged():
    inventory = _load_inventory()
    git_dashboards = _load_git_dashboards()

    inv_dashboards = {d["uid"]: d for d in inventory["dashboards"]}
    assert set(inv_dashboards) == set(git_dashboards)

    required_panel_fields = {
        "title",
        "datasource",
        "query",
        "unit",
        "thresholds",
        "variables",
        "links",
    }

    total_panels = 0
    for uid, src in git_dashboards.items():
        entry = inv_dashboards[uid]
        assert entry["title"] == src["title"]

        src_panels = [p for p in src.get("panels", []) if p.get("type") != "row"]
        inv_panels = entry["panels"]
        assert entry["panel_count"] == len(src_panels) == len(inv_panels)
        total_panels += len(inv_panels)

        src_vars = [v["name"] for v in src.get("templating", {}).get("list", [])]
        inv_vars = [v["name"] for v in entry["variables"]]
        assert inv_vars == src_vars

        src_links = [l["url"] for l in src.get("links", [])]
        inv_links = [l["url"] for l in entry["links"]]
        assert inv_links == src_links

        for src_panel, inv_panel in zip(src_panels, inv_panels):
            assert required_panel_fields.issubset(inv_panel.keys())
            assert inv_panel["title"] == src_panel["title"]

            src_exprs = [t["expr"] for t in src_panel.get("targets", []) if "expr" in t]
            inv_exprs = [q["expr"] for q in inv_panel["query"] if "expr" in q]
            assert inv_exprs == src_exprs

    summary = inventory["metadata"]["summary"]
    assert summary["total_dashboards"] == len(git_dashboards)
    assert summary["total_panels"] == total_panels


def test_legacy_and_shared_scopes_and_helm_copy():
    inventory = _load_inventory()
    by_uid = {d["uid"]: d for d in inventory["dashboards"]}

    legacy = by_uid["ow-observability-baseline"]
    assert legacy["scope"] == "tenant_legacy"
    assert legacy["read_only"] is False
    assert legacy["panel_count"] == 3

    for uid, dash in by_uid.items():
        if uid != "ow-observability-baseline":
            assert dash["scope"] == "shared_readonly"
            assert dash["read_only"] is True

    ir = by_uid["otterworks-incident-responder"]
    helm_copy = REPO_ROOT / ir["helm_template_copy"]["synced_json"]
    shared_src = REPO_ROOT / ir["source_file"]
    assert json.loads(helm_copy.read_text()) == json.loads(shared_src.read_text())


def test_every_delivery_catalog_service_is_tracked():
    inventory = _load_inventory()
    catalog = json.loads((REPO_ROOT / "platform/delivery/services.json").read_text())
    deployed_today = {
        p.stem for p in (REPO_ROOT / "infrastructure/helm/tenant-values/clickhouse").glob("*.yaml")
    }

    inv_services = {s["name"]: s for s in inventory["service_catalog"]}
    assert set(inv_services) == {s["name"] for s in catalog}

    for svc in catalog:
        entry = inv_services[svc["name"]]
        assert entry["deployed_in_tenant_today"] == (svc["name"] in deployed_today)

    summary = inventory["metadata"]["summary"]
    assert summary["total_catalog_services"] == len(catalog)
    assert summary["services_deployed_in_tenant_today"] == len(deployed_today)
    assert summary["services_not_yet_deployed_in_tenant"] == len(catalog) - len(deployed_today)


def test_trace_views_reference_existing_files():
    inventory = _load_inventory()
    trace_views = inventory["trace_views"]
    assert len(trace_views) >= 4
    for view in trace_views:
        src = REPO_ROOT / view["source_file"]
        assert src.is_file(), f"Trace view {view['id']} references missing file {src}"
        assert view["target_destination"] == "clickstack_ui"
