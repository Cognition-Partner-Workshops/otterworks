#!/usr/bin/env bash
# Run SQL against the otterworks-clickhouse tenant's ClickHouse over SSM.
#   source <(cloudworker/assume.sh engineer devin-<session id>)
#   scripts/clickhouse-sql.sh "SELECT ServiceName, count() FROM otel_logs GROUP BY 1"
#   scripts/clickhouse-sql.sh --lab "CREATE TABLE bot_lab.logs_copy AS default.otel_logs"
# Queries run with readonly=1. --lab drops that for scratch work and refuses any
# statement that does not name bot_lab. Schema changes to default.* ship as PRs
# through infrastructure/helm/observability-baseline/files/clickhouse/.
set -euo pipefail

region="${AWS_REGION:-us-east-1}"
namespace="otterworks-clickhouse"
lab=false
if [ "${1:-}" = --lab ]; then lab=true; shift; fi
[ "$#" -eq 1 ] || { sed -n '2,8p' "$0" >&2; exit 2; }
sql="$1"
fmt="${CH_FORMAT:-PrettyCompactMonoBlock}"

readonly_flag="--readonly=1"
if [ "$lab" = true ]; then
  grep -qi 'bot_lab\.' <<<"$sql" || { echo "--lab statements must name bot_lab.<table>" >&2; exit 2; }
  if grep -Eqi '(alter|drop|truncate|insert into|optimize|create)[^;]*\bdefault\.' <<<"$sql"; then
    echo "--lab must not write to default.*" >&2; exit 2
  fi
  readonly_flag=""
fi

id="$(aws ec2 describe-instances --region "$region" \
  --filters 'Name=tag:Name,Values=otterworks-dev-k3s' 'Name=instance-state-name,Values=running' \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
[[ "$id" =~ ^i-[[:xdigit:]]+$ ]] || { echo "k3s node not running: $id" >&2; exit 1; }

b64="$(printf '%s' "$sql" | base64 -w0)"
remote="K='k3s kubectl -n ${namespace}'; P=\$(\$K get pod -l app=clickstack -o name | head -1); [ -n \"\$P\" ] || P=\$(\$K get pod -o name | grep clickstack | head -1); echo '${b64}' | base64 -d | \$K exec -i \$P -- clickhouse-client ${readonly_flag} --multiquery --format ${fmt}"
params="$(jq -cn --arg c "$remote" '{commands:[$c],executionTimeout:["300"]}')"
cid="$(aws ssm send-command --region "$region" --instance-ids "$id" --document-name AWS-RunShellScript \
  --comment "clickhouse-sql ${AWS_ROLE_SESSION_NAME:-devin}" --parameters "$params" --query Command.CommandId --output text)"

status=Pending
for _ in $(seq 1 150); do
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
