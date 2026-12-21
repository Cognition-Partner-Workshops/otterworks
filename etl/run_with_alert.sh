#!/bin/bash
etl_dir="${BASH_SOURCE[0]%/*}"
if "$etl_dir/run.sh" "$@"; then
    exit 0
else
    status=$?
fi

source "$etl_dir/.env" 2>/dev/null || true
if [[ -z "${SLACK_WEBHOOK_URL:-}" ]]; then
    printf 'ETL alert not sent for %s: SLACK_WEBHOOK_URL is unset\n' "$1" >&2
elif ! SLACK_WEBHOOK_URL="$SLACK_WEBHOOK_URL" python3 - "$1" "$status" 2>/dev/null <<'PY'
import json
import os
import sys
from urllib.request import Request, urlopen

job, status = sys.argv[1:]
request = Request(
    os.environ["SLACK_WEBHOOK_URL"],
    data=json.dumps({"text": f"OtterWorks ETL: {job} failed (exit {status}). See the local cron log for details."}).encode(),
    headers={"Content-Type": "application/json"},
)
with urlopen(request, timeout=5) as response:
    if not 200 <= response.status < 300:
        sys.exit(1)
PY
then
    printf 'ETL alert delivery failed for %s\n' "$1" >&2
fi
exit "$status"
