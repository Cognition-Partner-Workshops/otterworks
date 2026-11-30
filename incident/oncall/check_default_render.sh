#!/usr/bin/env bash
set -euo pipefail

root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
base="${1:-origin/main}"
scratch="$(mktemp -d)"
trap 'rm -r "$scratch"' EXIT
git -C "$root" archive "$base" infrastructure/helm scripts/deploy-tenant.sh scripts/lib/tenant-common.sh | tar -x -C "$scratch"

for chart in "$root"/infrastructure/helm/*; do
  [[ -f "$chart/templates/deployment.yaml" ]] || continue
  name="${chart##*/}"
  args=("$name" --namespace otterworks-main --set image.tag=render-check)
  helm template "${args[@]}" "$scratch/infrastructure/helm/$name" > "$scratch/base"
  helm template "${args[@]}" "$chart" > "$scratch/current"
  diff -u "$scratch/base" "$scratch/current"
  echo "$name: byte-identical"
done

render_tenant_app() (
  local tree="$1" mode="$2" tenant="$3" service="$4" overlay key i
  REPO_ROOT="$tree"
  source "$tree/scripts/lib/tenant-common.sh"
  irsa_arn() { :; }
  JWT_SECRET=render-check DB_PASSWORD=render-check SECRET_KEY_BASE=render-check
  DB_ENDPOINT_HOST=db.example.invalid DB_ENDPOINT_PORT=5432 DB_SESSION_PORT=5432 DB_USER=render-check
  T_DB_NAME="$(tenant_db_name "$tenant")" T_REDIS_HOST=redis T_MEILI_URL=http://meilisearch:7700 T_WIRE_EVENTING=false
  S3_FILE_BUCKET=render-check S3_AUDIT_BUCKET=render-check DDB_AUDIT=render-check
  DDB_FILE_META=render-check DDB_FOLDERS=render-check DDB_VERSIONS=render-check DDB_SHARES=render-check
  DDB_NOTIF=render-check DDB_NOTIF_PREFS=render-check

  if [ "$mode" = legacy ]; then
    build_helm_args "$service" >&2
    overlay="$tree/infrastructure/helm/tenant-values/$tenant/$service.yaml"
    if [ -f "$overlay" ]; then EXTRA_ARGS+=(-f "$overlay"); fi
  else
    build_helm_args "$service" "$tenant" >&2
  fi
  for ((i=0; i<${#SECRET_KV[@]}; i+=2)); do
    key="${SECRET_KV[i]}"
    EXTRA_ARGS+=(--set-string "secrets.$key=${SECRET_KV[i+1]}")
  done
  helm template "$service" "$tree/infrastructure/helm/$service" \
    --namespace "otterworks-$tenant" --set image.tag=render-check "${EXTRA_ARGS[@]}"
)

tenant_backing_manifests() {
  awk '/^# ---------- Per-tenant Redis \+ MeiliSearch/{section=1}
    section && /<<\047YAML\047/{body=1; next}
    body && /^YAML$/{exit}
    body{print}' "$1/scripts/deploy-tenant.sh"
}

tenant_backing_manifests "$scratch" > "$scratch/base"
tenant_backing_manifests "$root" > "$scratch/current"
grep -q '^  name: redis$' "$scratch/current"
grep -q '^  name: meilisearch$' "$scratch/current"
diff -u "$scratch/base" "$scratch/current"

unset TENANT_REPLICA_OVERRIDE_CANARY
for tenant in finserv insurance main media mfg odl odl-before oncall retail; do
  for chart in "$root"/infrastructure/helm/*; do
    [[ -f "$chart/templates/deployment.yaml" ]] || continue
    name="${chart##*/}"
    render_tenant_app "$scratch" legacy "$tenant" "$name" > "$scratch/base"
    render_tenant_app "$root" current "$tenant" "$name" > "$scratch/current"
    diff -u "$scratch/base" "$scratch/current"
  done
  printf 'otterworks-%s: 13 app charts plus Redis and MeiliSearch byte-identical\n' "$tenant"
done

for tenant in main oncall; do
  replicas="$(TENANT_REPLICA_OVERRIDE_CANARY=oncall render_tenant_app "$root" current "$tenant" admin-service |
    awk '$1 == "replicas:" {print $2}')"
  expected=1
  if [ "$tenant" = oncall ]; then expected=0; fi
  if [ "$replicas" != "$expected" ]; then
    printf '%s/admin-service: expected replicas=%s, got %s\n' "$tenant" "$expected" "$replicas" >&2
    exit 1
  fi
  printf 'oncall candidate selected: %s/admin-service replicas=%s\n' "$tenant" "$replicas"
done
