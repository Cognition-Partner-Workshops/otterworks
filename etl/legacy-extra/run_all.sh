#!/bin/bash
set -euo pipefail
exec python3 "$(dirname "$0")/jobs/custbill_guard.py" "$@"
