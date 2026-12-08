#!/usr/bin/env bash
# Fail unless every external FROM in a Dockerfile is an exact image@sha256:digest
# entry from the approved base-image catalog. FROMs that name an earlier build
# stage are skipped.
#   release-base-check.sh <Dockerfile> [catalog.yaml]
set -euo pipefail
dockerfile="${1:?usage: release-base-check.sh <Dockerfile> [catalog.yaml]}"
catalog="${2:-$(cd "$(dirname "$0")/.." && pwd)/base-images.yaml}"
[[ -f "$dockerfile" ]] || { echo "::error::$dockerfile not found"; exit 2; }
[[ -f "$catalog" ]] || { echo "::error::$catalog not found"; exit 2; }

declare -A approved=()
while read -r ref; do approved[$ref]=1; done < <(
  sed -nE 's/^[[:space:]]*image:[[:space:]]*["'\'']?([^"'\''[:space:]#]+)["'\'']?.*$/\1/p' "$catalog")
(( ${#approved[@]} > 0 )) || { echo "::error::no images found in $catalog"; exit 2; }

declare -A stages=()
fail=0 count=0
# Join backslash continuations, then read FROM instructions.
while read -r -a words; do
  (( ${#words[@]} )) || continue
  [[ "${words[0],,}" == from ]] || continue
  args=()
  for w in "${words[@]:1}"; do [[ "$w" == --* ]] || args+=("$w"); done
  ref="${args[0]:-}"
  if (( ${#args[@]} >= 3 )) && [[ "${args[1],,}" == as ]]; then alias="${args[2],,}"; else alias=""; fi
  count=$((count + 1))
  if [[ -n "${stages[${ref,,}]:-}" ]]; then
    echo "ok   FROM $ref (earlier build stage)"
  elif [[ "$ref" =~ @sha256:[0-9a-f]{64}$ && -n "${approved[$ref]:-}" ]]; then
    echo "ok   FROM $ref"
  else
    echo "::error file=$dockerfile::FROM $ref is not an approved image@sha256:digest from ${catalog#"$PWD/"}"
    fail=1
  fi
  [[ -n "$alias" ]] && stages[$alias]=1
done < <(sed -e ':a' -e '/\\$/N; s/\\\n/ /; ta' "$dockerfile")

(( count > 0 )) || { echo "::error file=$dockerfile::no FROM instruction found"; exit 1; }
exit $fail
