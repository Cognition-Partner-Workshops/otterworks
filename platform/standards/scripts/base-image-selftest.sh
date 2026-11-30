#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
python="${PYTHON:-python3}"
unset GITHUB_STEP_SUMMARY

expect() {
  local want="$1" pattern="$2" label="$3" output rc=0
  shift 3
  output="$("$@" 2>&1)" || rc=$?
  if [[ "$rc" == "$want" && "$output" == *"$pattern"* ]]; then
    printf 'ok   %s\n' "$label"
  else
    printf 'FAIL %s (exit %s, expected %s and %s)\n%s\n' "$label" "$rc" "$want" "$pattern" "$output" >&2
    return 1
  fi
}

mkdir -p "$scratch/.github/workflows"
# Baselines copied verbatim from demo-devops-reimage at f10f0ab.
cp -R "$here/tests/reimage-baseline/." "$scratch/"
printf '%s\n' \
  'jobs:' '  build-and-push:' '    strategy:' '      matrix:' '        service:' \
  '          - { name: api-gateway, context: api-gateway }' \
  '          - { name: collab-service, context: collab-service }' > "$scratch/.github/workflows/docker-build.yml"
gate="$here/scripts/release-dockerfiles-check.sh"
expect 1 '0 passed, 2 failed' 'reimage baseline rejected' "$gate" "$scratch"

cp "$here/examples/sample-service/Dockerfile" "$scratch/collab-service/Dockerfile"
"$python" - "$here/base-images.yaml" "$scratch" <<'PY'
import json
import sys
from pathlib import Path

import yaml

entries = yaml.safe_load(Path(sys.argv[1]).read_text())["base_images"]
images = {entry["name"]: entry["image"] for entry in entries}
root = Path(sys.argv[2])
(root / "api-gateway" / "Dockerfile").write_text(
    f"FROM {images['golang-1.27-alpine']} AS build\n"
    f"FROM {images['alpine-3.24']} AS runtime\n"
    "FROM runtime\nUSER 10001:10001\n"
)
digests = dict(entry["image"].split("@") for entry in entries)
eol = {cycle: False for entry in entries for cycle in entry["eol_products"]}
(root / "current.json").write_text(json.dumps({"digests": digests, "eol": eol}))
eol["go/1.27"] = True
(root / "eol.json").write_text(json.dumps({"digests": digests, "eol": eol}))
eol["go/1.27"] = False
tag = images["alpine-3.24"].split("@")[0]
digests[tag] = "sha256:" + "0" * 64
(root / "moved.json").write_text(json.dumps({"digests": digests, "eol": eol}))
PY
expect 0 '2 passed, 0 failed' 'compliant release Dockerfiles accepted' "$gate" "$scratch"
printf '%s\n' 'FROM alpine AS alpine' 'USER 10001' > "$scratch/api-gateway/Dockerfile"
expect 1 'BASE-01 FROM alpine' 'self alias cannot bypass approval' "$gate" "$scratch"
sed -i 's/^USER .*/USER 1e3/' "$scratch/collab-service/Dockerfile"
expect 1 'BASE-02 the final stage runs as USER 1e3' 'non-UID numeric syntax rejected' "$gate" "$scratch"
rm "$scratch/api-gateway/Dockerfile"
expect 1 'Dockerfile missing' 'missing release Dockerfile rejected' "$gate" "$scratch"
sed -i 's/        service:/        service: []/; /          - /d' "$scratch/.github/workflows/docker-build.yml"
expect 1 'expected a non-empty release service matrix' 'empty matrix rejected' "$gate" "$scratch"

drift=("$python" "$here/scripts/base-image-drift.py")
expect 0 '0 failed' 'matching digests and active support' "${drift[@]}" --today 2026-11-30 --offline "$scratch/current.json"
expect 1 'digest drift' 'moved upstream digest rejected' "${drift[@]}" --today 2026-11-30 --offline "$scratch/moved.json"
expect 1 'go/1.27 is EOL' 'upstream EOL rejected' "${drift[@]}" --today 2026-11-30 --offline "$scratch/eol.json"
expect 1 'support ended 2027-03-31' 'expired support date rejected' "${drift[@]}" --today 2027-04-01 --offline "$scratch/current.json"
printf '{}\n' > "$scratch/missing.json"
expect 1 'registry check failed' 'unverifiable digest rejected' "${drift[@]}" --today 2026-11-30 --offline "$scratch/missing.json"
