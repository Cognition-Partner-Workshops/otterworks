#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
exec conftest test --no-color --parser dockerfile --policy "$here/policy/conftest" \
  --data "$here/base-images.yaml" --namespace platform.dockerfile "$@"
