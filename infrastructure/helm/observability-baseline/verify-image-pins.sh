#!/usr/bin/env bash
set -euo pipefail

# Verify that every *Image entry in values.yaml is pinned as
# repo:tag@sha256:<64-hex> and (unless --format-only is passed) resolves
# against the registry / container runtime before deploying.

CHART_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VALUES_FILE="${CHART_DIR}/values.yaml"
FORMAT_ONLY=false

if [ "${1:-}" = "--format-only" ]; then
  FORMAT_ONLY=true
elif [ "$#" -gt 0 ]; then
  echo "Usage: $0 [--format-only]" >&2
  exit 2
fi

mapfile -t IMAGE_LINES < <(grep -E '^[[:alnum:]_]+Image:[[:space:]]+' "$VALUES_FILE")
if [ "${#IMAGE_LINES[@]}" -eq 0 ]; then
  echo "ERROR: no *Image keys found in $VALUES_FILE" >&2
  exit 1
fi

for line in "${IMAGE_LINES[@]}"; do
  key="${line%%:*}"
  ref="${line#*: }"
  ref="${ref#"${ref%%[![:space:]]*}"}"
  ref="${ref%"${ref##*[![:space:]]}"}"

  if [[ ! "$ref" =~ ^[^:@[:space:]]+:[^:@[:space:]]+@sha256:[0-9a-f]{64}$ ]]; then
    echo "FAIL [$key]: invalid pin format (expected repo:tag@sha256:<64-hex>): $ref" >&2
    exit 1
  fi

  if [ "$FORMAT_ONLY" = true ]; then
    echo "OK (format) [$key]: $ref"
    continue
  fi

  tag_ref="${ref%@sha256:*}"
  pinned_digest="sha256:${ref#*@sha256:}"

  if command -v crane >/dev/null 2>&1; then
    live_digest="$(crane digest "$tag_ref")"
    if [ "$live_digest" != "$pinned_digest" ]; then
      echo "FAIL [$key]: $tag_ref resolved to $live_digest, expected $pinned_digest" >&2
      exit 1
    fi
    echo "OK (crane) [$key]: $ref"
  elif command -v docker >/dev/null 2>&1 && docker buildx version >/dev/null 2>&1; then
    live_digest="$(docker buildx imagetools inspect "$tag_ref" | awk '/^Digest:[[:space:]]+sha256:/ {print $2; exit}')"
    if [ "$live_digest" != "$pinned_digest" ]; then
      echo "FAIL [$key]: $tag_ref resolved to ${live_digest:-<none>}, expected $pinned_digest" >&2
      exit 1
    fi
    echo "OK (docker buildx) [$key]: $ref"
  elif command -v k3s >/dev/null 2>&1; then
    k3s crictl pull "$ref" >/dev/null
    echo "OK (k3s crictl pull) [$key]: $ref"
  elif command -v crictl >/dev/null 2>&1; then
    crictl pull "$ref" >/dev/null
    echo "OK (crictl pull) [$key]: $ref"
  else
    echo "ERROR: need crane, docker buildx, k3s crictl, or crictl to verify registry resolution (or pass --format-only)" >&2
    exit 1
  fi
done
