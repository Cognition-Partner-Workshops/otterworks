#!/usr/bin/env bash
set -euo pipefail
dest="${1:?usage: install-conftest.sh <bin-dir>}"
mkdir -p "$dest"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
asset=conftest_0.56.0_Linux_x86_64.tar.gz
curl -fsSL --retry 3 "https://github.com/open-policy-agent/conftest/releases/download/v0.56.0/$asset" -o "$scratch/$asset"
printf '%s  %s\n' 620f41640d63bbde1646a108ce2816ba54c980466ceebb7e754dda2d508e8cd5 "$scratch/$asset" | sha256sum -c -
tar -xzf "$scratch/$asset" -C "$dest" conftest
