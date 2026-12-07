#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || "$(uname -s)/$(uname -m)" != Linux/x86_64 ]]; then
  echo "Usage (linux/amd64): $0 <bin-directory>" >&2
  exit 2
fi
mkdir -p "$1"
bin="$(realpath "$1")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"

download() {
  local url="$1" checksum="$2" asset="${1##*/}"
  curl --fail --silent --show-error --location --retry 3 -o "$asset" "$url"
  printf '%s  %s\n' "$checksum" "$asset" | sha256sum --check
}

mode="${TOOL_MODE:-full}"
if [[ "${POLICY_ONLY:-}" == true ]]; then mode=policy; fi
case "$mode" in policy|static|full|rescan|base) ;; *) exit 2 ;; esac

if [[ "$mode" == policy || "$mode" == static || "$mode" == full ]]; then
  download https://github.com/open-policy-agent/conftest/releases/download/v0.56.0/conftest_0.56.0_Linux_x86_64.tar.gz \
    620f41640d63bbde1646a108ce2816ba54c980466ceebb7e754dda2d508e8cd5
  tar -xzf conftest_0.56.0_Linux_x86_64.tar.gz -C "$bin" conftest
fi
if [[ "$mode" == static || "$mode" == full ]]; then
  download https://github.com/hadolint/hadolint/releases/download/v2.14.0/hadolint-linux-x86_64 \
    6bf226944684f56c84dd014e8b979d27425c0148f61b3bd99bcc6f39e9dc5a47
  install hadolint-linux-x86_64 "$bin/hadolint"
fi
if [[ "$mode" == rescan || "$mode" == base || "$mode" == full ]]; then
  download https://github.com/aquasecurity/trivy/releases/download/v0.73.0/trivy_0.73.0_Linux-64bit.tar.gz \
    2edd39da482bb4e9831962487b68f68e3928ec3137794757f54d00383d79547b
  tar -xzf trivy_0.73.0_Linux-64bit.tar.gz -C "$bin" trivy
fi
