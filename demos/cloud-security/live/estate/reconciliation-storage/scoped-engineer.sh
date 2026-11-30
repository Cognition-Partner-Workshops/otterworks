#!/usr/bin/env bash
# Engineer role narrowed by engineer-session-policy.json to this fixture and its state key.
#   source <(demos/cloud-security/live/estate/reconciliation-storage/scoped-engineer.sh devin-<session id>)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
session=${1:?usage: scoped-engineer.sh <session name>}
: "${CW_AWS_ACCESS_KEY_ID:?}" "${CW_AWS_SECRET_ACCESS_KEY:?}" "${CW_ENGINEER_ROLE_ARN:?}"
creds="$(env -u AWS_PROFILE -u AWS_SESSION_TOKEN \
  AWS_ACCESS_KEY_ID="$CW_AWS_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$CW_AWS_SECRET_ACCESS_KEY" \
  aws sts assume-role --region us-east-1 --role-arn "$CW_ENGINEER_ROLE_ARN" --role-session-name "$session" \
  --policy "$(jq -c . "$here/engineer-session-policy.json")" --duration-seconds 3600 \
  --query Credentials --output json)"
printf 'export AWS_ACCESS_KEY_ID=%q\n' "$(jq -r .AccessKeyId <<<"$creds")"
printf 'export AWS_SECRET_ACCESS_KEY=%q\n' "$(jq -r .SecretAccessKey <<<"$creds")"
printf 'export AWS_SESSION_TOKEN=%q\n' "$(jq -r .SessionToken <<<"$creds")"
echo "scoped-engineer.sh: session $session until $(jq -r .Expiration <<<"$creds")" >&2
