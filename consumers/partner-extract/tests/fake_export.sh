#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$2" "$3" > "${EXPORT_CAPTURE:?}"
if [[ ${FAKE_EXPORT_FAIL:-0} == 1 ]]; then
  exit 8
fi
cp -- "${RAW_FIXTURE:?}" "$4"
