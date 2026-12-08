#!/usr/bin/env bash
# Encryption and logging policy gate for infrastructure/terraform.
#   ./check.sh             scan the app-layer Terraform (fails on any violation)
#   ./check.sh --selftest  also prove the gate fails on a known-bad fixture
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tf_dir="$here/../terraform"
config="$here/checkov.yaml"

command -v checkov >/dev/null || { echo "checkov not found: pip install -r $here/requirements.txt" >&2; exit 2; }

if [[ "${1:-}" == "--selftest" ]]; then
  echo "=== Self-test: gate must fail on fixtures/noncompliant ==="
  if checkov --config-file "$config" -d "$here/fixtures/noncompliant" >/tmp/policy-selftest.txt 2>&1; then
    cat /tmp/policy-selftest.txt
    echo "Self-test failed: the noncompliant fixture passed the gate" >&2
    exit 1
  fi
  grep -E '^Check: ' /tmp/policy-selftest.txt | sort -u
  echo "Self-test passed: the gate rejects the noncompliant fixture"
  echo
fi

echo "=== Encryption and logging policy: infrastructure/terraform ==="
checkov --config-file "$config" -d "$tf_dir"
