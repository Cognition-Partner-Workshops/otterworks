#!/usr/bin/env bash
set -euo pipefail

root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
base="${1:-origin/main}"
scratch="$(mktemp -d)"
trap 'rm -r "$scratch"' EXIT
git -C "$root" archive "$base" infrastructure/helm | tar -x -C "$scratch"

for chart in "$root"/infrastructure/helm/*; do
  [[ -f "$chart/templates/deployment.yaml" ]] || continue
  name="${chart##*/}"
  args=("$name" --namespace otterworks-main --set image.tag=render-check)
  helm template "${args[@]}" "$scratch/infrastructure/helm/$name" > "$scratch/base"
  helm template "${args[@]}" "$chart" > "$scratch/current"
  diff -u "$scratch/base" "$scratch/current"
  echo "$name: byte-identical"
done

REPO_ROOT="$root"
source "$root/scripts/lib/tenant-common.sh"
irsa_arn() { :; }
JWT_SECRET='' DB_PASSWORD='' SECRET_KEY_BASE=''
DB_ENDPOINT_HOST=db.example.invalid DB_SESSION_PORT=5432 DB_USER=render-check
T_WIRE_EVENTING=false

assert_admin_replicas() {
  local tenant="$1" expected="$2" replicas
  build_helm_args admin-service "$tenant"
  replicas="$(helm template admin-service "$root/infrastructure/helm/admin-service" \
    --namespace "otterworks-$tenant" --set image.tag=render-check \
    "${EXTRA_ARGS[@]}" --show-only templates/deployment.yaml | awk '$1 == "replicas:" {print $2}')"
  if [ "$replicas" != "$expected" ]; then
    printf '%s/admin-service: expected replicas=%s, got %s\n' "$tenant" "$expected" "$replicas" >&2
    return 1
  fi
  printf '%s/admin-service: replicas=%s\n' "$tenant" "$replicas"
}

assert_admin_replicas main 1
assert_admin_replicas oncall 0
