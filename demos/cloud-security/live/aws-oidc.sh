#!/usr/bin/env bash
# Source with: source aws-oidc.sh engineer|cloud-guard <32-character session ID>.

_csec_install_oidc() (
    set -e
    local staging
    staging="$(mktemp)"
    trap 'rm -f "$staging"' EXIT
    # CognitionAI/actions@962affd, setup-aws-oidc/dist/index.js: DEVIN_OIDC_SCRIPT.
    # Send the general token over stdin, and omit the upstream debugging command.
    cat > "$staging" <<'DEVIN_OIDC'
#!/usr/bin/env bash
# devin-oidc: exchange the Devin session's general OIDC token for a
# short-lived audience-scoped OIDC token (RFC 8693 token exchange).
set -euo pipefail

# Same Devin data dir lookup as devin_bash_env, with a per-platform default.
[ "$(uname -s)" = Darwin ] && DEFAULT_DEVIN_DIR="$HOME/.devin" || DEFAULT_DEVIN_DIR=/opt/.devin
DEVIN_DIR="${DEVIN_DIR:-${DEVIN_REMOTE_STATE_DIR:-$DEFAULT_DEVIN_DIR}}"
TOKEN_FILE="${DEVIN_OIDC_TOKEN_FILE:-$DEVIN_DIR/oidc_token}"

usage() {
  cat <<'EOF'
Usage:
  devin-oidc token --audience <aud> [--subject-keys "<keys>"] [--exchange-url <url>]
  devin-oidc print-general-token

Commands:
  token                Exchange the general token and print the resulting token

Options:
  --audience       Audience claim for the exchanged token (required)
  --subject-keys   Space-delimited claim names composing the token's sub
                   (default: "org_id")
  --exchange-url   Token exchange endpoint. Defaults to {iss}/api/oidc/token
                   from the general token, with a gitproxy fallback (the
                   session-local git-manager.local proxy, then the public
                   git-manager host) when the server requires the git proxy.

Environment:
  DEVIN_OIDC_TOKEN_FILE     General token path (default: oidc_token in the
                            Devin data dir)
  DEVIN_OIDC_EXCHANGE_URL   Default exchange endpoint override
EOF
}

die() {
  echo "devin-oidc: $1" >&2
  exit 1
}

read_general_token() {
  [ -r "$TOKEN_FILE" ] || die "no general OIDC token at $TOKEN_FILE (is this a Devin session?)"
  cat "$TOKEN_FILE"
}

b64url_decode() {
  local s="${1//-/+}"
  s="${s//_//}"
  while [ $((${#s} % 4)) -ne 0 ]; do s="$s="; done
  printf '%s' "$s" | base64 -d
}

# json_field <json> <key>: extract a top-level string field without jq.
json_field() {
  printf '%s' "$1" | grep -o "\"$2\"[[:space:]]*:[[:space:]]*\"[^\"]*\"" | head -1 | sed 's/.*:[[:space:]]*"\(.*\)"/\1/'
}

issuer_from_token() {
  local payload
  payload=$(printf '%s' "$1" | cut -d. -f2)
  json_field "$(b64url_decode "$payload")" iss
}

# The tenant gitproxy serves /oidc/ on the git-manager host and forwards it to
# the webserver with the attestation header attached. The git-manager host is
# "git-manager." + the issuer's base domain (e.g. app.devin.ai -> devin.ai).
gitproxy_exchange_url() {
  local host base
  host="${1#*://}"
  host="${host%%/*}"
  base="${host#*.}"
  echo "https://git-manager.$base/oidc/token"
}

# The session-local gitproxy runs on the hypervisor of dedicated Firecracker
# VMs, reachable at git-manager.local (see the /etc/hosts entry the session
# setup adds), and serves the same /oidc/ route. Prefer it over the public
# git-manager host so the exchange stays on the tenant's own proxy.
LOCAL_GITPROXY_EXCHANGE_URL="http://git-manager.local:7000/oidc/token"

# try_exchange <url> [curl args...]: on success print the exchanged token and return 0.
try_exchange() {
  local url="$1" out http body
  shift
  out=$(curl -sS --connect-timeout 5 --max-time 30 "$@" -w '\n%{http_code}' -X POST "$url" \
    --data-urlencode "grant_type=urn:ietf:params:oauth:grant-type:token-exchange" \
    --data-urlencode "subject_token@/dev/stdin" \
    --data-urlencode "subject_token_type=urn:ietf:params:oauth:token-type:jwt" \
    --data-urlencode "audience=$AUDIENCE" \
    --data-urlencode "subject_keys=$SUBJECT_KEYS" < <(printf '%s' "$GENERAL_TOKEN") 2>/dev/null) || {
    LAST_ERROR="request to $url failed"
    return 1
  }
  http="${out##*$'\n'}"
  body="${out%$'\n'*}"
  if [ "$http" != "200" ]; then
    LAST_ERROR="HTTP $http from $url"
    [[ "$body" == *"git proxy"* ]] && LAST_ERROR="$LAST_ERROR (git proxy required)"
    return 1
  fi
  local token
  token=$(json_field "$body" access_token)
  [ -n "$token" ] || { LAST_ERROR="no access_token in response from $url"; return 1; }
  echo "$token"
}

cmd_token() {
  AUDIENCE=""
  SUBJECT_KEYS="org_id"
  local exchange_url="${DEVIN_OIDC_EXCHANGE_URL:-}"
  while [ $# -gt 0 ]; do
    case "$1" in
      --audience) AUDIENCE="$2"; shift 2 ;;
      --subject-keys) SUBJECT_KEYS="$2"; shift 2 ;;
      --exchange-url) exchange_url="$2"; shift 2 ;;
      *) die "unknown option: $1" ;;
    esac
  done
  [ -n "$AUDIENCE" ] || die "--audience is required"

  GENERAL_TOKEN=$(read_general_token)
  LAST_ERROR=""

  if [ -n "$exchange_url" ]; then
    try_exchange "$exchange_url" || die "$LAST_ERROR"
    return
  fi

  local issuer
  issuer=$(issuer_from_token "$GENERAL_TOKEN")
  [ -n "$issuer" ] || die "could not read iss claim from the general token"
  try_exchange "$issuer/api/oidc/token" && return
  local direct_error="$LAST_ERROR"
  case "$direct_error" in
    *"git proxy required"*)
      # Dedicated gitproxy tenants must exchange through the tenant gitproxy.
      # Try the session-local proxy first, then the public git-manager host.
      # -4: macOS sends the AAAA lookup for .local to mDNS, which outlasts the connect timeout.
      try_exchange "$LOCAL_GITPROXY_EXCHANGE_URL" -4 && return
      local local_error="$LAST_ERROR"
      try_exchange "$(gitproxy_exchange_url "$issuer")" && return
      die "token exchange failed. direct: $direct_error; local gitproxy: $local_error; gitproxy: $LAST_ERROR"
      ;;
  esac
  die "token exchange failed: $direct_error"
}

case "${1:-}" in
  token) shift; cmd_token "$@" ;;
  -h|--help|help|"") usage; [ "${1:-}" = "" ] && exit 1 || exit 0 ;;
  *) die "unknown command: $1 (see devin-oidc --help)" ;;
esac
DEVIN_OIDC
    if [[ -w /usr/local/bin ]]; then
        install -m 0755 "$staging" /usr/local/bin/devin-oidc
    else
        sudo -n install -m 0755 "$staging" /usr/local/bin/devin-oidc
    fi
)

_csec_assume() {
    local role keys session credentials access_key secret_key session_token
    if [[ $- == *x* ]]; then
        printf 'Disable shell tracing before assuming the role.\n' >&2
        return 2
    fi
    case "${1:-}" in
        engineer) role=engineer; keys='org_id requesting_user_id' ;;
        cloud-guard) role=cloud-guard-readonly; keys='org_id service_user_id' ;;
        *) printf 'Usage: source aws-oidc.sh engineer|cloud-guard <session ID>\n' >&2; return 2 ;;
    esac
    session=${2:-${DEVIN_SESSION_ID:-}}
    session=${session#session-}
    if [[ ! $session =~ ^[a-f0-9]{32}$ ]]; then
        printf 'Supply the 32-character Devin session ID.\n' >&2
        return 2
    fi
    command -v devin-oidc >/dev/null || _csec_install_oidc || return

    credentials="$(
        set -o pipefail
        devin-oidc token --audience sts.amazonaws.com --subject-keys "$keys" |
            python3 -c '
import os
import subprocess
import sys

token = sys.stdin.buffer.read().strip()
if not token:
    sys.exit("OIDC exchange returned no token.")
with os.fdopen(os.memfd_create("aws-web-identity"), "wb") as request:
    request.write(token)
    request.flush()
    fd = request.fileno()
    command = ["aws", "sts", "assume-role-with-web-identity",
               "--web-identity-token", f"file:///proc/self/fd/{fd}", *sys.argv[1:]]
    sys.exit(subprocess.run(command, pass_fds=(fd,)).returncode)
' --no-sign-request --region us-east-1 \
                --role-arn "arn:aws:iam::599083837640:role/csec-20261129l-$role" \
                --role-session-name "devin-$session" \
                --query Credentials --output json --no-cli-pager
    )" || return
    access_key="$(jq -er '.AccessKeyId' <<< "$credentials")" || return
    secret_key="$(jq -er '.SecretAccessKey' <<< "$credentials")" || return
    session_token="$(jq -er '.SessionToken' <<< "$credentials")" || return
    export AWS_ACCESS_KEY_ID="$access_key" AWS_SECRET_ACCESS_KEY="$secret_key" AWS_SESSION_TOKEN="$session_token"
    export AWS_DEFAULT_REGION=us-east-1 AWS_REGION=us-east-1
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    printf 'Source this file to export the assumed role credentials.\n' >&2
    exit 2
fi
if _csec_assume "$@"; then
    unset -f _csec_install_oidc _csec_assume
else
    unset -f _csec_install_oidc _csec_assume
    return 1
fi
