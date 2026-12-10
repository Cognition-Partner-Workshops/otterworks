#!/usr/bin/env bash
# Per-event Loki vs ClickHouse parity for the Alloy log dual-write in otterworks-clickhouse.
#   source <(cloudworker/assume.sh engineer devin-<session id>)
#   scripts/log-event-parity.sh --start 2026-12-10T21:50:00Z --end 2026-12-10T22:20:00Z [--dump lost]
# Ships observability/migration/log_event_parity.py to the k3s node over SSM and runs it there
# (read-only: Loki HTTP API, clickhouse-client --readonly=1, kubectl get). Exit 1 = parity failed.
set -euo pipefail

region="${AWS_REGION:-us-east-1}"
namespace="otterworks-clickhouse"
[ "$#" -ge 4 ] || { sed -n '2,6p' "$0" >&2; exit 2; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
script_b64="$(base64 -w0 "${here}/observability/migration/log_event_parity.py")"
args="$(printf '%q ' "$@")"

id="$(aws ec2 describe-instances --region "$region" \
  --filters 'Name=tag:Name,Values=otterworks-dev-k3s' 'Name=instance-state-name,Values=running' \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
[[ "$id" =~ ^i-[[:xdigit:]]+$ ]] || { echo "k3s node not running: $id" >&2; exit 1; }

remote="set -o pipefail; f=\$(mktemp); trap 'rm -f \$f' EXIT; echo '${script_b64}' | base64 -d > \$f; \
loki=\$(k3s kubectl -n ${namespace} get svc loki -o jsonpath='{.spec.clusterIP}'); \
python3 \$f --namespace ${namespace} --loki-url http://\$loki:3100 ${args}"
params="$(jq -cn --arg c "$remote" '{commands:[$c],executionTimeout:["600"]}')"
cid="$(aws ssm send-command --region "$region" --instance-ids "$id" --document-name AWS-RunShellScript \
  --comment "log-event-parity ${AWS_ROLE_SESSION_NAME:-devin}" --parameters "$params" --query Command.CommandId --output text)"

status=Pending
for _ in $(seq 1 300); do
  status="$(aws ssm get-command-invocation --region "$region" --command-id "$cid" --instance-id "$id" \
    --query Status --output text 2>/dev/null || echo Pending)"
  case "$status" in Success|Failed|Cancelled|TimedOut) break ;; esac
  sleep 2
done
aws ssm get-command-invocation --region "$region" --command-id "$cid" --instance-id "$id" \
  --query StandardOutputContent --output text
err="$(aws ssm get-command-invocation --region "$region" --command-id "$cid" --instance-id "$id" \
  --query StandardErrorContent --output text)"
[ -z "$err" ] || [ "$err" = None ] || echo "$err" >&2
[ "$status" = Success ]
