import json
import os
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "observability/migration/inventory/alerts.yaml"
PROM_RULE_FILES = [
    "observability/prometheus/alerts.yml",
    "observability/prometheus/recording_rules.yml",
    "observability/prometheus/incident_alerts.yml",
    "infrastructure/helm/document-service/files/incident_alerts.yml",
    "incident/oncall/prometheus.yaml",
]
GRAFANA_RULES = "observability/grafana/provisioning/alerting/alert-rules.yml"
REQUIRED = {"id", "kind", "name", "source", "expr", "labels", "metrics_read", "services", "tenant", "routing"}
SCOPES = {"selects-tenant", "selects-tenant-when-emitted", "other-tenants-only", "not-tenant-signal",
          "compose-only"}


@pytest.fixture(scope="module")
def inventory():
    return yaml.safe_load(INVENTORY.read_text())


def test_every_git_prometheus_rule_has_an_entry(inventory):
    have = {(e["source"].get("file"), e["source"].get("group"), e["name"], e["source"].get("index"))
            for e in inventory["rules"]}
    for rel in PROM_RULE_FILES:
        doc = yaml.safe_load((ROOT / rel).read_text())
        for group in doc.get("spec", doc)["groups"]:
            for index, rule in enumerate(group["rules"]):
                name = rule.get("alert") or rule.get("record")
                assert (rel, group["name"], name, index) in have, f"{rel}:{group['name']}:{name}"


def test_every_git_grafana_rule_has_an_entry(inventory):
    uids = {e["source"].get("uid") for e in inventory["rules"] if e["source"]["system"] == "compose-grafana"}
    doc = yaml.safe_load((ROOT / GRAFANA_RULES).read_text())
    assert uids == {r["uid"] for g in doc["groups"] for r in g["rules"]}


def test_entries_are_complete_and_unique(inventory):
    ids = [e["id"] for e in inventory["rules"]]
    assert len(ids) == len(set(ids))
    for e in inventory["rules"]:
        assert REQUIRED <= e.keys(), e["id"]
        assert e["tenant"]["scope"] in SCOPES, e["id"]
        if e["kind"] == "alert":
            assert {"for", "severity", "annotations", "links"} <= e.keys(), e["id"]


def test_every_catalog_service_is_listed(inventory):
    catalog = [s["name"] for s in json.loads((ROOT / "platform/delivery/services.json").read_text())]
    listed = {s["name"]: s for s in inventory["services"]}
    assert list(listed) == catalog
    assert all("deployed_in_tenant" in s for s in listed.values())


def test_live_counts_match_summary(inventory):
    live = [e for e in inventory["rules"] if e["source"]["system"] == "shared-prometheus"]
    assert len(live) == inventory["summary"]["live_entries"]
    assert len(inventory["rules"]) == inventory["summary"]["entries"]


@pytest.mark.skipif(not os.environ.get("OTTERWORKS_LIVE_DUMP"), reason="needs OTTERWORKS_LIVE_DUMP")
def test_every_live_rule_has_an_entry(inventory):
    dump = Path(os.environ["OTTERWORKS_LIVE_DUMP"])
    groups = json.loads((dump / "prom-rules-api.json").read_text())["data"]["groups"]
    have = {(e["source"]["group"], e["source"]["index"], e["name"])
            for e in inventory["rules"] if e["source"]["system"] == "shared-prometheus"}
    for g in groups:
        for index, rule in enumerate(g["rules"]):
            assert (g["name"], index, rule["name"]) in have, f"{g['name']}:{rule['name']}"
