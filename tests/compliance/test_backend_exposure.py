import json
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
BACKENDS = {
    "admin-service", "analytics-service", "audit-service", "auth-service",
    "collab-service", "document-service", "file-service", "notification-service",
    "report-service", "search-service",
}
EDGE = {"api-gateway", "web-app", "admin-dashboard"}


def render(*command):
    return subprocess.run(
        command, cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout


def test_compose_backend_ports_are_opt_in_and_loopback_only():
    compose = ("docker", "compose", "-f", "docker-compose.infra.yml", "-f", "docker-compose.yml")
    defaults = json.loads(render(*compose, "config", "--format", "json"))["services"]
    local = json.loads(render(
        *compose, "-f", "docker-compose.backend-dev.yml", "config", "--format", "json",
    ))["services"]

    for name in BACKENDS:
        assert not defaults[name].get("ports"), name
        assert local[name]["ports"], name
        assert all(port["host_ip"] == "127.0.0.1" for port in local[name]["ports"]), name

    for name in EDGE:
        assert defaults[name]["ports"], name


@pytest.mark.parametrize("chart", sorted(BACKENDS | EDGE))
def test_helm_defaults_to_ingress_only_for_edge_charts(chart):
    manifest = render("helm", "template", chart, f"infrastructure/helm/{chart}", "--set", "image.tag=test")
    assert ("\nkind: Ingress\n" in manifest) == (chart in EDGE)
