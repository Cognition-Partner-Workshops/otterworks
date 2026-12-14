"""Lint and verify the default and opt-in renders of the core charts."""

import json
import subprocess
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
CATALOG = Path(__file__).with_name("services.json")
IMAGE = ["--set", "image.repository=example.invalid/otterworks,image.tag=ci"]
TOPOLOGIES = {"topology.kubernetes.io/zone", "kubernetes.io/hostname"}


def render(chart, flags):
    subprocess.run(["helm", "lint", "--strict", str(chart), *IMAGE, *flags], check=True)
    manifests = subprocess.check_output(
        ["helm", "template", "resilience-check", str(chart), *IMAGE, *flags],
        text=True,
    )
    return [obj for obj in yaml.safe_load_all(manifests) if obj]


def one(manifests, kind):
    matches = [obj for obj in manifests if obj["kind"] == kind]
    assert len(matches) == 1, f"expected one {kind}, found {len(matches)}"
    return matches[0]


def check_profile(manifests, enabled):
    deployment = one(manifests, "Deployment")
    spec = deployment["spec"]
    pod = spec["template"]["spec"]
    if not enabled:
        assert spec["replicas"] == 1
        assert {"PodDisruptionBudget", "HorizontalPodAutoscaler"}.isdisjoint(
            obj["kind"] for obj in manifests
        )
        assert "topologySpreadConstraints" not in pod
        assert "podAntiAffinity" not in pod.get("affinity", {})
        return

    assert "replicas" not in spec, "HPA must own replicas"
    assert spec["strategy"]["type"] == "RollingUpdate"
    assert spec["strategy"]["rollingUpdate"]["maxUnavailable"] == 0
    labels = spec["selector"]["matchLabels"]
    assert labels == spec["template"]["metadata"]["labels"]
    assert labels["app.kubernetes.io/instance"] == deployment["metadata"]["name"]
    assert labels["app.kubernetes.io/name"]

    pdb = one(manifests, "PodDisruptionBudget")
    assert pdb["apiVersion"] == "policy/v1"
    assert pdb["spec"]["maxUnavailable"] == 1
    assert pdb["spec"]["selector"]["matchLabels"] == labels

    hpa = one(manifests, "HorizontalPodAutoscaler")
    assert hpa["apiVersion"] == "autoscaling/v2"
    assert hpa["spec"]["scaleTargetRef"] == {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "name": deployment["metadata"]["name"],
    }
    assert (hpa["spec"]["minReplicas"], hpa["spec"]["maxReplicas"]) == (2, 3)
    assert hpa["spec"]["metrics"] == [
        {
            "type": "Resource",
            "resource": {
                "name": "cpu",
                "target": {"type": "Utilization", "averageUtilization": 70},
            },
        }
    ]
    assert all(container["resources"]["requests"]["cpu"] for container in pod["containers"])

    spread = pod["topologySpreadConstraints"]
    assert len(spread) == len(TOPOLOGIES)
    assert {constraint["topologyKey"] for constraint in spread} == TOPOLOGIES
    for constraint in spread:
        assert constraint["maxSkew"] == 1
        assert constraint["whenUnsatisfiable"] == "ScheduleAnyway"
        assert constraint["labelSelector"]["matchLabels"] == labels

    affinity = pod["affinity"]["podAntiAffinity"]
    assert "requiredDuringSchedulingIgnoredDuringExecution" not in affinity
    (preference,) = affinity["preferredDuringSchedulingIgnoredDuringExecution"]
    assert preference["podAffinityTerm"]["topologyKey"] == "kubernetes.io/hostname"
    assert preference["podAffinityTerm"]["labelSelector"]["matchLabels"] == labels


def main():
    for service in json.loads(CATALOG.read_text()):
        if not service.get("core"):
            continue
        name = service["name"]
        chart = ROOT / "infrastructure" / "helm" / name
        check_profile(render(chart, []), enabled=False)
        profile = render(chart, ["-f", str(chart / "values-resilience.yaml")])
        check_profile(profile, enabled=name != "document-service")
        if name == "document-service":
            assert one(profile, "Deployment")["spec"]["strategy"] == {"type": "Recreate"}
        if name == "api-gateway":
            assert one(profile, "ConfigMap")["data"]["RATE_LIMIT_RPS"] == "50"
        print(f"{name}: default and resilience profiles passed", flush=True)


if __name__ == "__main__":
    main()
