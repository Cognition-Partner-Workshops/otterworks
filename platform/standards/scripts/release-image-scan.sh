#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 || ( "$1" != docker && "$1" != remote ) ]]; then
  echo "Usage: $0 <docker|remote> <image> <name>" >&2
  exit 2
fi
source="$1"
image="$2"
name="$3"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "== $name: Trivy ($image)"
platform=()
if [[ "$source" == remote ]]; then platform=(--platform linux/amd64); fi
cd "$tmp"
# Do not inherit the repository's general-purpose .trivyignore.
trivy --config /dev/null image --image-src "$source" "${platform[@]}" \
  --scanners vuln --ignorefile /dev/null \
  --db-repository mirror.gcr.io/aquasec/trivy-db --java-db-repository mirror.gcr.io/aquasec/trivy-java-db \
  --no-progress --format json --output scan.json "$image"
counts="$(jq -er '
  select(.SchemaVersion == 2 and .ArtifactType == "container_image") |
  [.Results[]?.Vulnerabilities[]?.Severity] |
  [(map(select(. == "CRITICAL")) | length), (map(select(. == "HIGH")) | length)] | @tsv
' scan.json)"
IFS=$'\t' read -r critical high <<< "$counts"
printf '%s: CRITICAL=%d HIGH=%d\n' "$name" "$critical" "$high"
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  printf '| Image | CRITICAL | HIGH |\n|---|---:|---:|\n| %s | %d | %d |\n' \
    "$name" "$critical" "$high" >> "$GITHUB_STEP_SUMMARY"
fi
if (( critical > 0 )); then
  jq -r '.Results[]? | .Target as $target | .Vulnerabilities[]? | select(.Severity == "CRITICAL") |
    [$target, .VulnerabilityID, .PkgName, .InstalledVersion, .FixedVersion] | @tsv' scan.json
  exit 1
fi
