#!/usr/bin/env bash
# Read-only replay of the database-access checks. Changes no access.
#   NAME_PREFIX=<fixture name prefix> verify.sh devin-<session id>
# Reads use the observer role; the two probe invocations use the engineer role
# (the only role allowed lambda:InvokeFunction). Output is masked: role labels only.
set -euo pipefail
session=${1:?role session name, e.g. devin-<session id>}
prefix=${NAME_PREFIX:?set NAME_PREFIX to the fixture name prefix}
repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
export AWS_DEFAULT_REGION=us-east-1 AWS_REGION=us-east-1 AWS_PAGER=''
failures=0
row() { printf '| %s | %s | %s | %s |\n' "$1" "$2" "$3" "$4"; [[ $4 == pass ]] || failures=$((failures + 1)); }

# shellcheck disable=SC1090
source <("$repo/cloudworker/assume.sh" observer "$session") 2>/dev/null
sg() { aws ec2 describe-security-groups --filters "Name=tag:Name,Values=$prefix-$1" --query 'SecurityGroups[0].GroupId' --output text; }
db_sg=$(sg pg); app_sg=$(sg app); maint_sg=$(sg maint)
db=$(aws rds describe-db-instances --db-instance-identifier "$prefix-pg" \
  --query 'DBInstances[0].[PubliclyAccessible,length(VpcSecurityGroups),DBParameterGroups[0].DBParameterGroupName]' --output text)
read -r public groups params <<<"$db"
force_ssl=$(aws rds describe-db-parameters --db-parameter-group-name "$params" \
  --query "Parameters[?ParameterName=='rds.force_ssl'].ParameterValue" --output text)
sources=$(aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$db_sg" \
  --query 'SecurityGroupRules[?!IsEgress].[ReferencedGroupInfo.GroupId || CidrIpv4, FromPort]' --output text |
  while read -r src port; do
    case $src in "$app_sg") echo "application:$port" ;; "$maint_sg") echo "maintenance:$port" ;; *) echo "other:$port" ;; esac
  done | sort | paste -sd, -)

# shellcheck disable=SC1090
source <("$repo/cloudworker/assume.sh" engineer "$session") 2>/dev/null
probe() {
  local out; out=$(mktemp)
  aws lambda invoke --function-name "$prefix-$1" --payload '{}' "$out" >/dev/null
  jq -c '{ok, tls, error_type}' "$out"; rm -f "$out"
}
app=$(probe app); maint=$(probe maint)

printf 'Replay at %s\n\n' "$(date -u +%FT%TZ)"
printf '| Check | Expected | Observed | Result |\n| --- | --- | --- | --- |\n'
r() { local result=pass; [[ $3 == "$2" ]] || result=FAIL; row "$1" "$2" "$3" "$result"; }
r "Database publicly accessible" "False" "$public"
r "Database security groups" "1" "$groups"
r "rds.force_ssl" "1" "$force_ssl"
r "Database ingress sources" "application:5432" "$sources"
r "Application probe connects over TLS" "true/true" "$(jq -r '"\(.ok)/\(.tls)"' <<<"$app")"
r "Maintenance probe connects" "false" "$(jq -r '.ok' <<<"$maint")"
printf '\nMaintenance probe error: %s\n' "$(jq -r '.error_type // "none"' <<<"$maint")"
exit $((failures > 0))
