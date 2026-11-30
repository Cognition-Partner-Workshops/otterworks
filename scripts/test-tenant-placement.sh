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
    "eks update-kubeconfig"|"dynamodb update-item"|"dynamodb put-item") ;;
    "ecr get-login-password") echo test ;;
    *) return 1 ;;
  esac
}
docker() { [ "$1" = login ] && cat >/dev/null; }
git() { [ "$1" = config ]; }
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
    create)
      [ "$2" = namespace ] || return 1
      printf 'apiVersion: v1\nkind: Namespace\nmetadata: {name: %s}\n' "$3" ;;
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
  case "$1" in status|repo) return 0 ;; esac
  [ "$1 $2" = "upgrade --install" ] || return 1
  shift 2
  [ "$1" != ingress-nginx ] || return 0
  if [ "$1" = analytics-service ] && [ "${force_cronjob:-false}" = true ]; then
    set -- "$@" --set cronjob.enabled=true
  fi
  printf '\n---\n' >> "${rendered}"
  command helm template "$@" >> "${rendered}"
}
export -f aws date docker git terraform kubectl helm

render_tenant() {
  AWS_ACCOUNT_ID=000000000000 KUBERNETES_SERVICE_HOST=offline \
    DB_PASSWORD=test JWT_SECRET=test SECRET_KEY_BASE=test \
    bash "$1/scripts/deploy-tenant.sh" "${@:2}" --profile full --image-tag test >/dev/null
}
render_dev() {
  AWS_ACCOUNT_ID=000000000000 IMAGE_TAG=test DB_PASSWORD=test JWT_SECRET=test SECRET_KEY_BASE=test \
    bash "$1/scripts/deploy-dev.sh" --skip-terraform --skip-build >/dev/null
}
render_cd() {
  AWS_ACCOUNT_ID=000000000000 KUBERNETES_SERVICE_HOST=offline \
    DB_PASSWORD=test JWT_SECRET=test SECRET_KEY_BASE=test \
    GITHUB_TOKEN= REPO_HTTPS_URL= REPO_DIR="$1" OP=deploy REDEPLOY=true \
    TENANT_ID=main TENANT_BRANCH=main TTL=never HOST_SUFFIX=otterworks.app \
    bash "$1/demo-platform/runner/entrypoint.sh" >/dev/null
}
rendered="${fixtures}/off.yaml" render_tenant "$PWD" main
rendered="${fixtures}/preferred.yaml" force_cronjob=true render_tenant "$PWD" placement-test --nodepool-placement preferred
rendered="${fixtures}/required.yaml" force_cronjob=true render_tenant "$PWD" placement-test --nodepool-placement required
rendered="${fixtures}/dev.yaml" render_dev "$PWD"
rendered="${fixtures}/cd.yaml" render_cd "$PWD"

if [ "$#" -gt 0 ]; then
  mkdir "${fixtures}/base"
  command git archive "$1" scripts/deploy-{tenant,dev}.sh scripts/lib/{tenant-common,ingress-nginx}.sh \
    demo-platform/{runner/entrypoint,lib/control-common}.sh infrastructure/helm |
    tar -xf - -C "${fixtures}/base"
  for id in placement-test infrastructure/helm/tenant-values/*; do
    id="${id##*/}"
    rendered="${fixtures}/baseline-${id}.yaml" render_tenant "${fixtures}/base" "${id}"
    rendered="${fixtures}/default-${id}.yaml" render_tenant "$PWD" "${id}"
    cmp "${fixtures}/baseline-${id}.yaml" "${fixtures}/default-${id}.yaml"
    printf 'PASS: all default manifests for %s are byte-identical to %s\n' "${id}" "$1"
  done
  for path in dev cd; do
    rendered="${fixtures}/baseline-${path}.yaml" "render_${path}" "${fixtures}/base"
    cmp "${fixtures}/baseline-${path}.yaml" "${fixtures}/${path}.yaml"
    printf 'PASS: %s deploy rendered manifests are byte-identical to %s\n' "${path}" "$1"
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
for mode in ("off", "dev", "cd"):
    pods = dict(pod_specs(mode))
    wanted = expected | {"analytics-service-usage-rollup"} if mode == "dev" else expected
    assert pods.keys() == wanted, pods.keys() ^ wanted
    for name, spec in pods.items():
        assert "nodeSelector" not in spec and "affinity" not in spec, (mode, name)
    print(f"PASS: {len(pods)} {mode} workload templates have no placement constraint")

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
