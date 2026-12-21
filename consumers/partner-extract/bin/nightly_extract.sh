#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)

if [[ ${FINANCE_WAREHOUSE_ENABLED:-true} != true ]]; then
  printf '%s\n' 'finance warehouse is disabled'
  exit 0
fi
if (( $# > 2 )); then
  printf '%s\n' 'usage: nightly_extract.sh [YYYY-MM-DD] [output.csv]' >&2
  exit 2
fi
extract_date=${1:-$(date -d yesterday +%F)}
if [[ ! $extract_date =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] ||
   ! normalized=$(date -d "$extract_date" +%F 2>/dev/null) ||
   [[ $normalized != "$extract_date" || $extract_date < 2020-01-01 ]]; then
  printf '%s\n' 'extract date must be a valid YYYY-MM-DD on or after 2020-01-01' >&2
  exit 2
fi
output=${2:-partner-invoices-$extract_date.csv}
directory=$(cd -- "$(dirname -- "$output")" && pwd)
output="$directory/$(basename -- "$output")"
work=$(mktemp -d "$directory/.partner-extract.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
export_file="$work/rows.csv"
if ! "${FINANCE_EXPORT_PYTHON:-python3}" "$ROOT/../../warehouse/lakehouse/export.py" partner "$extract_date" "$export_file" > "$work/lakehouse.log" 2>&1; then
  printf '%s\n' 'Lakehouse extraction failed; no CSV published' >&2
  exit 1
fi
bash "$ROOT/bin/postprocess.sh" "$export_file" "$work/partner.csv"
mv -- "$work/partner.csv" "$output"
bash "$ROOT/bin/sftp_push.sh" "$output"
printf 'Extracted %s to %s\n' "$extract_date" "$output"
