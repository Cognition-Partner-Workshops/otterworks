#!/usr/bin/env bash
# Read-only checks before a fresh fixture is created. Run with the observer role.
#   TF_VAR_account_id=<sandbox account> preflight.sh
set -euo pipefail
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=''
series=lp-csec-20261130t
prefix=$series-storage-recon-
want=${RUN_TOKEN:-CSEC_20261130T}
fail() { printf 'preflight: FAIL %s\n' "$*" >&2; exit 1; }

[[ "$(aws sts get-caller-identity --query Account --output text)" == "${TF_VAR_account_id:?}" ]] ||
  fail "caller is not in the sandbox account"
echo "preflight: sandbox account and region us-east-1 confirmed"

labels() {
  local fixture=$1
  aws resourcegroupstaggingapi get-resources --tag-filters "Key=CsecFixture,Values=$fixture" --output json |
    jq -r --arg s "$series" '.ResourceTagMappingList[] | (.Tags | from_entries) as $t
      | select(($t.Name // .ResourceARN) | test($s)) | $t.run_token // "untagged"'
  if [[ $fixture == iam ]]; then
    for r in $(aws iam list-roles --query "Roles[?starts_with(RoleName, '$series-iam-')].RoleName" --output text); do
      aws iam list-role-tags --role-name "$r" --query "Tags[?Key=='run_token'].Value | [0] || 'untagged'" --output text
    done
  fi
}
iam=$(labels iam | sort -u); network=$(labels network | sort -u)
printf 'preflight: iam run labels: %s; network run labels: %s\n' "${iam//$'\n'/,}" "${network//$'\n'/,}"
[[ -n $iam && $iam == "$network" && $(wc -l <<<"$iam") -eq 1 && $iam == "$want" ]] ||
  fail "IAM and network fixtures do not share exactly one run label equal to $want"

aws s3api head-bucket --bucket "${prefix}exports" 2>/dev/null && fail "bucket ${prefix}exports already exists"
[[ -z $(aws ec2 describe-volumes --filters "Name=tag:Name,Values=${prefix}*" --query 'Volumes[].VolumeId' --output text) ]] ||
  fail "fixture volumes already exist"
[[ -z $(aws ec2 describe-snapshots --owner-ids self --filters "Name=tag:Name,Values=${prefix}*" --query 'Snapshots[].SnapshotId' --output text) ]] ||
  fail "fixture snapshots already exist"
[[ -z $(aws kms list-aliases --query "Aliases[?starts_with(AliasName, 'alias/$prefix')].AliasName" --output text) ]] ||
  fail "fixture KMS aliases already exist"
echo "preflight: no existing ${prefix}* bucket, volume, snapshot or alias"
