#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
fixtures="$(mktemp -d)"
trap 'rm -rf "${fixtures}"' EXIT
export rendered

aws() {
  case "$1 $2" in
    "ecr describe-images") printf 'sha256:%064d\n' 0 ;;
    "iam get-role") echo '{"Statement":[{"Condition":{"StringLike":{"oidc.invalid:sub":"system:serviceaccount:otterworks-*:*"}}}]}' ;;
    *) return 1 ;;
  esac
}
date() {
  case "${*: -1}" in
    +%Y-%m-%dT%H:%M:%SZ) echo 2026-01-01T00:00:00Z ;;
    +%s) echo 1767225600 ;;
    *) command date "$@" ;;
  esac
}
terraform() {
  case "${*: -1}" in
    rds_endpoint) echo db.invalid:5432 ;;
    irsa_role_arns) echo '{}' ;;
    oidc_provider_url) echo https://oidc.invalid ;;
  esac
}
kubectl() {
  case "$1" in
    apply)
      printf '\n---\n' >> "${rendered}"
      cat >> "${rendered}" ;;
    -n)
      if [ "$3" = apply ]; then
        printf '\n---\n' >> "${rendered}"
        cat >> "${rendered}"
      fi ;;
  esac
}
helm() {
  [ "$1 $2" = "upgrade --install" ] || return 1
  shift 2
  if [ "$1" = analytics-service ] && [ "${force_cronjob:-false}" = true ]; then
    set -- "$@" --set cronjob.enabled=true
  fi
  printf '\n---\n' >> "${rendered}"
  command helm template "$@" >> "${rendered}"
}
export -f aws date terraform kubectl helm

render_tenant() {
  AWS_ACCOUNT_ID=000000000000 KUBERNETES_SERVICE_HOST=offline \
    DB_PASSWORD=test JWT_SECRET=test SECRET_KEY_BASE=test \
    bash "$1/scripts/deploy-tenant.sh" "${@:2}" --profile full --image-tag test >/dev/null
}
rendered="${fixtures}/off.yaml" render_tenant "$PWD" main
rendered="${fixtures}/preferred.yaml" force_cronjob=true render_tenant "$PWD" placement-test --nodepool-placement preferred
rendered="${fixtures}/required.yaml" force_cronjob=true render_tenant "$PWD" placement-test --nodepool-placement required

if [ "$#" -gt 0 ]; then
  mkdir "${fixtures}/base"
  git archive "$1" scripts/deploy-tenant.sh scripts/lib/tenant-common.sh infrastructure/helm |
    tar -xf - -C "${fixtures}/base"
  for id in placement-test infrastructure/helm/tenant-values/*; do
    id="${id##*/}"
    rendered="${fixtures}/baseline-${id}.yaml" render_tenant "${fixtures}/base" "${id}"
    rendered="${fixtures}/default-${id}.yaml" render_tenant "$PWD" "${id}"
    cmp "${fixtures}/baseline-${id}.yaml" "${fixtures}/default-${id}.yaml"
    printf 'PASS: all default manifests for %s are byte-identical to %s\n' "${id}" "$1"
  done
fi

command helm template analytics-standalone infrastructure/helm/analytics-service \
  --set image.tag=test --set cronjob.enabled=true > "${fixtures}/standalone.yaml"

python3 - "${fixtures}" <<'PY'
import sys
from pathlib import Path

import yaml

with open("demo-platform/k8s/karpenter/nodepool.yaml") as pools:
    pool = next(doc for doc in yaml.safe_load_all(pools) if doc["kind"] == "NodePool")

term = {"matchExpressions": [
    {"key": "karpenter.sh/nodepool", "operator": "In", "values": [pool["metadata"]["name"]]},
]}
affinities = {
    "preferred": {
        "preferredDuringSchedulingIgnoredDuringExecution": [{"weight": 100, "preference": term}],
    },
    "required": {
        "requiredDuringSchedulingIgnoredDuringExecution": {"nodeSelectorTerms": [term]},
    },
}


def pod_specs(mode):
    with (Path(sys.argv[1]) / f"{mode}.yaml").open() as manifests:
        for doc in yaml.safe_load_all(manifests):
            if not doc:
                continue
            if doc["kind"] == "Deployment":
                yield doc["metadata"]["name"], doc["spec"]["template"]["spec"]
            elif doc["kind"] == "CronJob":
                yield doc["metadata"]["name"], doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]


expected = {
    "admin-dashboard", "admin-service", "analytics-service", "api-gateway",
    "audit-service", "auth-service", "collab-service", "document-service",
    "file-service", "meilisearch", "notification-service", "redis",
    "report-service", "search-service", "web-app",
}
off = dict(pod_specs("off"))
assert off.keys() == expected, off.keys() ^ expected
for name, spec in off.items():
    assert "nodeSelector" not in spec and "affinity" not in spec, name
print(f"PASS: {len(off)} default tenant Deployments have no placement constraint")

expected.add("analytics-service-usage-rollup")
for mode, affinity in affinities.items():
    pods = dict(pod_specs(mode))
    assert pods.keys() == expected, pods.keys() ^ expected
    for name, spec in pods.items():
        assert "nodeSelector" not in spec, (mode, name)
        assert spec.get("affinity") == {"nodeAffinity": affinity}, (mode, name, spec.get("affinity"))
    print(f"PASS: {len(pods)} tenant workload templates have only {mode} Karpenter affinity")

standalone = dict(pod_specs("standalone"))
assert standalone.keys() == {"analytics-standalone", "analytics-standalone-usage-rollup"}
for name, spec in standalone.items():
    assert "nodeSelector" not in spec and "affinity" not in spec, name
print("PASS: standalone analytics workloads have no placement constraint")
PY
