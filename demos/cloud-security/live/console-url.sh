#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    ""|--open) ;;
    *) printf 'Usage: %s [--open]\n' "$0" >&2; exit 2 ;;
esac

python3 - "${1:-}" <<'PY'
import json
import os
import subprocess
import sys
from urllib.parse import urlencode
from urllib.request import urlopen

endpoint = "https://signin.aws.amazon.com/federation"
session = {}
for key, env in (
    ("sessionId", "AWS_ACCESS_KEY_ID"),
    ("sessionKey", "AWS_SECRET_ACCESS_KEY"),
    ("sessionToken", "AWS_SESSION_TOKEN"),
):
    value = os.environ.get(env)
    if not value:
        sys.exit("Assume a short-lived AWS role first.")
    session[key] = value
params = {"Action": "getSigninToken", "Session": json.dumps(session)}
try:
    with urlopen(f"{endpoint}?{urlencode(params)}", timeout=20) as response:
        token = json.load(response)["SigninToken"]
except (OSError, KeyError, ValueError):
    sys.exit("AWS federation did not return a sign-in token.")

url = f"{endpoint}?" + urlencode({
    "Action": "login",
    "Destination": "https://console.aws.amazon.com/console/home?region=us-east-1",
    "SigninToken": token,
})
if sys.argv[1] == "--open":
    result = subprocess.run(["xdg-open", url], check=False,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode:
        sys.exit("Could not open the AWS console.")
else:
    print(url)
PY
