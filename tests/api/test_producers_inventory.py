import json
import shutil
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
INVENTORY_PATH = REPO_ROOT / "observability/migration/inventory/producers.yaml"
CATALOG_PATH = REPO_ROOT / "platform/delivery/services.json"
BASELINE_COMPONENTS = {"clickstack", "baseline-log-collector", "baseline-log-agent", "loki"}


def _load_yaml(path: Path):
    try:
        import yaml

        return yaml.safe_load(path.read_text())
    except ModuleNotFoundError:
        pass

    for cmd in (
        [
            "/usr/bin/python3",
            "-c",
            "import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))",
            str(path),
        ],
        [
            "ruby",
            "-ryaml",
            "-rjson",
            "-e",
            "puts JSON.generate(YAML.safe_load(File.read(ARGV[0])))",
            str(path),
        ],
    ):
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                return json.loads(res.stdout)
    raise RuntimeError(f"No YAML parser available to load {path}")


def test_producers_inventory_covers_all_catalog_services():
    assert INVENTORY_PATH.is_file(), f"Missing {INVENTORY_PATH}"
    inv = _load_yaml(INVENTORY_PATH)
    catalog = json.loads(CATALOG_PATH.read_text())

    assert inv["metadata"]["tenant"] == "clickhouse"
    assert inv["metadata"]["namespace"] == "otterworks-clickhouse"

    services = {s["name"]: s for s in inv["services"]}
    catalog_names = {s["name"] for s in catalog}
    assert set(services) == catalog_names

    deployed = [s["name"] for s in inv["services"] if s["deployed_in_tenant"]]
    not_deployed = [s["name"] for s in inv["services"] if not s["deployed_in_tenant"]]
    assert len(deployed) == 5
    assert len(not_deployed) == 8

    for entry in catalog:
        svc = services[entry["name"]]
        assert svc["context"] == entry["context"]
        assert svc["deployed_in_tenant"] is bool(entry.get("core", False))
        for field in (
            "language",
            "runtime",
            "framework",
            "metrics",
            "otlp",
            "logs",
            "opentelemetry",
            "alert_and_panel_metric_dependencies",
        ):
            assert field in svc, f"{entry['name']} missing {field}"
        assert "service_monitor" in svc["metrics"]
        assert "rendered_otel_exporter_otlp_endpoint" in svc["otlp"]
        assert "destination_today" in svc["logs"]
        assert "already_has" in svc["opentelemetry"]
        assert "recommended_sdk" in svc["opentelemetry"]
        assert svc["opentelemetry"]["recommended_sdk"]["packages"]


def test_producers_inventory_covers_all_baseline_components():
    inv = _load_yaml(INVENTORY_PATH)
    baseline = {b["name"]: b for b in inv["baseline_components"]}
    assert set(baseline) == BASELINE_COMPONENTS
    for name, comp in baseline.items():
        assert comp["deployed_in_tenant"] is True
        assert comp["metrics"]["service_monitor"]["rendered_with_crd"] is False
        assert "otlp" in comp
        assert "logs" in comp


def test_producers_inventory_gaps_are_well_formed():
    inv = _load_yaml(INVENTORY_PATH)
    gaps = inv.get("gaps", [])
    assert len(gaps) >= 5
    ids = [g["id"] for g in gaps]
    assert len(ids) == len(set(ids)), "Duplicate gap IDs"
    for g in gaps:
        for field in ("id", "severity", "category", "affected", "summary"):
            assert g.get(field), f"Gap {g.get('id')} missing {field}"


def test_producers_inventory_matches_helm_template():
    helm = shutil.which("helm") or str(Path.home() / ".local/bin/helm")
    if not Path(helm).exists():
        return

    import yaml

    inv = _load_yaml(INVENTORY_PATH)
    catalog = json.loads(CATALOG_PATH.read_text())
    services = {s["name"]: s for s in inv["services"]}

    for entry in catalog:
        name = entry["name"]
        chart = REPO_ROOT / "infrastructure/helm" / name
        cmd = [
            helm,
            "template",
            name,
            str(chart),
            "--namespace",
            "otterworks-clickhouse",
            "--api-versions",
            "monitoring.coreos.com/v1",
            "--set",
            "image.tag=main",
            "--set",
            "replicaCount=1",
            "--set",
            "networkPolicy.enabled=false",
            "--set",
            "service.type=ClusterIP",
            "--set",
            "ingress.enabled=false",
        ]
        if entry.get("port"):
            cmd += [
                "--set",
                f"service.port={entry['port']}",
                "--set",
                f"service.targetPort={entry['port']}",
            ]
        if name == "analytics-service":
            cmd += ["--set", "cronjob.enabled=false"]
        overlay = REPO_ROOT / "infrastructure/helm/tenant-values/clickhouse" / f"{name}.yaml"
        if overlay.is_file():
            cmd += ["-f", str(overlay)]

        rendered = subprocess.check_output(cmd, text=True)
        docs = [d for d in yaml.safe_load_all(rendered) if d]
        sms = [d for d in docs if d.get("kind") == "ServiceMonitor"]
        assert (len(sms) > 0) == services[name]["metrics"]["service_monitor"]["rendered_with_crd"]
        if sms:
            has_rel = (sms[0]["metadata"].get("labels") or {}).get("release") == "prometheus"
            assert has_rel == services[name]["metrics"]["service_monitor"]["has_release_prometheus_label"]

        deps = [d for d in docs if d.get("kind") == "Deployment"]
        otel_endpoint = None
        for dep in deps:
            for c in dep["spec"]["template"]["spec"]["containers"]:
                for env in c.get("env") or []:
                    if env.get("name") == "OTEL_EXPORTER_OTLP_ENDPOINT":
                        otel_endpoint = env.get("value")
        assert otel_endpoint == services[name]["otlp"]["rendered_otel_exporter_otlp_endpoint"]

    baseline_rendered = subprocess.check_output(
        [
            helm,
            "template",
            "observability-baseline",
            str(REPO_ROOT / "infrastructure/helm/observability-baseline"),
            "--namespace",
            "otterworks-clickhouse",
            "--api-versions",
            "monitoring.coreos.com/v1",
        ],
        text=True,
    )
    baseline_docs = [d for d in yaml.safe_load_all(baseline_rendered) if d]
    assert not any(d.get("kind") == "ServiceMonitor" for d in baseline_docs)
