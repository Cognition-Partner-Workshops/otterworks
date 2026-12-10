#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
namespace=otterworks-clickhouse
source "$repo/demo-platform/lib/control-common.sh"
tenant_cli="$repo/demo-platform/scripts/tenant.sh"
postgres=(kubectl -n otterworks-platform exec -i statefulset/postgres -- psql -U otterworks_admin -d otterworks -v ON_ERROR_STOP=1)

# Register before creating the namespace or database. Dashboard checkout would
# enqueue the full-profile runner rather than this CPU-capped core deploy.
key='{"PK":{"S":"TENANT#clickhouse"},"SK":{"S":"META"}}'
record="$(aws dynamodb get-item --region "$AWS_REGION" --table-name "$CONTROL_TABLE" \
  --consistent-read --key "$key" --output json)"
if jq -e '.Item == null' <<<"$record" >/dev/null; then
  active_reapers="$(kubectl -n otterworks-platform get cronjob demo-platform-reaper -o json |
    jq -r '.status.active[]? | .name')"
  if [ -n "$active_reapers" ]; then
    while IFS= read -r reaper; do
      kubectl -n otterworks-platform wait --for=condition=complete "job/$reaper" --timeout=15m
    done <<<"$active_reapers"
  fi
  now="$(ctl_now)"
  item="$(jq -nc --argjson now "$now" --argjson expires "$((now + 72*3600))" '
    {PK:{S:"TENANT#clickhouse"},SK:{S:"META"},id:{S:"clickhouse"},
     status:{S:"deploying"},owner:{S:"observability-baseline"},tier:{S:"A"},
     branch:{S:"demo-observability-migration"},namespace:{S:"otterworks-clickhouse"},
     db_name:{S:"otterworks_clickhouse"},persistent:{BOOL:false},
     url:{S:"https://t-clickhouse.demo.otterworks.app"},
     api_url:{S:"https://api-t-clickhouse.demo.otterworks.app"},
     created_at:{N:($now|tostring)},checked_out_at:{N:($now|tostring)},
     last_seen_at:{N:($now|tostring)},expires_at:{N:($expires|tostring)}}')"
  aws dynamodb put-item --region "$AWS_REGION" --table-name "$CONTROL_TABLE" \
    --condition-expression 'attribute_not_exists(PK)' --item "$item"
  ctl_audit clickhouse checkout 'core observability baseline'
elif ! jq -e '.Item.owner.S == "observability-baseline" and .Item.namespace.S == "otterworks-clickhouse"' \
    <<<"$record" >/dev/null; then
  echo "The ClickHouse tenant is already registered by a different provisioner." >&2
  exit 1
fi

if [ "$("${postgres[@]}" -Atc "SELECT count(*) FROM pg_database WHERE datname = 'otterworks_clickhouse'")" = 0 ]; then
  "${postgres[@]}" -c 'CREATE DATABASE otterworks_clickhouse'
fi

DB_PASSWORD="$(kubectl -n otterworks-platform get secret otterworks-postgres -o jsonpath='{.data.DB_PASSWORD}' | base64 -d)"
export DB_PASSWORD
DB_VIA_PGBOUNCER=false "$repo/scripts/deploy-tenant.sh" clickhouse \
  --ttl never --profile core --host-suffix demo.otterworks.app --database-ready
unset DB_PASSWORD
kubectl -n "$namespace" patch resourcequota tenant-quota --type=merge \
  -p '{"spec":{"hard":{"requests.cpu":"1"}}}'
kubectl annotate namespace "$namespace" demo/cpu-request-quota=1 --overwrite
kubectl -n "$namespace" wait --for=condition=available --timeout=4m \
  deploy/api-gateway deploy/auth-service deploy/file-service deploy/document-service deploy/web-app
ctl_set_active clickhouse https://t-clickhouse.demo.otterworks.app \
  https://api-t-clickhouse.demo.otterworks.app otterworks_clickhouse "$namespace" \
  "$(kubectl get namespace "$namespace" -o jsonpath='{.metadata.annotations.demo/expires-at-epoch}')"
"$tenant_cli" pin clickhouse true

kubectl -n monitoring get secret obs-basic-auth -o json |
  jq --arg ns "$namespace" '{apiVersion, kind, type, data, metadata:{name:.metadata.name, namespace:$ns}}' |
  kubectl apply --server-side -f -

if ! kubectl -n "$namespace" get secret baseline-otlp -o name --ignore-not-found | grep -q .; then
  openssl rand -hex 32 | tr -d '\n' |
    kubectl -n "$namespace" create secret generic baseline-otlp --from-file=key=/dev/stdin
fi

loki_helm_args=()
if [ "${ENABLE_LEGACY_LOKI:-false}" = "true" ]; then
  loki_helm_args+=(--set loki.enabled=true)
fi

helm upgrade --install observability-baseline "$repo/infrastructure/helm/observability-baseline" \
  --namespace "$namespace" "${loki_helm_args[@]}" --wait --timeout 8m

if [ "${ENABLE_LEGACY_LOKI:-false}" = "true" ]; then
  aws secretsmanager get-secret-value --region "${AWS_REGION:-us-east-1}" \
    --secret-id otterworks/dev/observability/logins --query SecretString --output text |
    python3 "$repo/scripts/register-observability-loki.py"
fi
