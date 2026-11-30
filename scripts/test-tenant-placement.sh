#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
rendered="$(mktemp)"
trap 'rm -f "${rendered}"' EXIT
export rendered

aws() { printf 'sha256:%064d\n' 0; }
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
  if [ "$1" = analytics-service ]; then
    set -- "$@" --set cronjob.enabled=true
  fi
  printf '\n---\n' >> "${rendered}"
  command helm template "$@" >> "${rendered}"
}
export -f aws terraform kubectl helm

AWS_ACCOUNT_ID=000000000000 KUBERNETES_SERVICE_HOST=offline \
  DB_PASSWORD=test JWT_SECRET=test SECRET_KEY_BASE=test \
  bash scripts/deploy-tenant.sh main --profile full --image-tag test >/dev/null

printf '\n---\n' >> "${rendered}"
command helm template analytics-standalone infrastructure/helm/analytics-service \
  --set image.tag=test --set cronjob.enabled=true >> "${rendered}"

python3 - "${rendered}" <<'PY'
import sys

import yaml

with open(sys.argv[1]) as manifests, open("demo-platform/k8s/karpenter/nodepool.yaml") as pools:
    pool = next(doc for doc in yaml.safe_load_all(pools) if doc["kind"] == "NodePool")
    selector = {"karpenter.sh/nodepool": pool["metadata"]["name"]}
    docs = [doc for doc in yaml.safe_load_all(manifests) if doc]
    deployments = {
        doc["metadata"]["name"]: doc["spec"]["template"]["spec"]
        for doc in docs
        if doc["kind"] == "Deployment"
    }
    cronjobs = {
        doc["metadata"]["name"]: doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        for doc in docs
        if doc["kind"] == "CronJob"
    }

assert "nodeSelector" not in deployments.pop("analytics-standalone")
assert "nodeSelector" not in cronjobs["analytics-standalone-usage-rollup"]
assert cronjobs["analytics-service-usage-rollup"]["nodeSelector"] == selector

expected = {
    "admin-dashboard", "admin-service", "analytics-service", "api-gateway",
    "audit-service", "auth-service", "collab-service", "document-service",
    "file-service", "meilisearch", "notification-service", "redis",
    "report-service", "search-service", "web-app",
}
assert deployments.keys() == expected, deployments.keys() ^ expected
for name, spec in deployments.items():
    assert spec.get("nodeSelector") == selector, (name, spec.get("nodeSelector"))

print(f"PASS: all {len(deployments)} tenant Deployments and the opt-in CronJob require {selector}")
print("PASS: standalone analytics workloads have no node selector")
PY
