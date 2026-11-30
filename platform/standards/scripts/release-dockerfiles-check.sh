#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
root="${1:-$(cd "$here/../.." && pwd)}"

matrix="$("${PYTHON:-python3}" - "$root/.github/workflows/docker-build.yml" <<'PY'
import sys

import yaml

try:
    with open(sys.argv[1]) as workflow:
        matrix = yaml.safe_load(workflow)["jobs"]["build-and-push"]["strategy"]["matrix"]["service"]
    if not isinstance(matrix, list) or not matrix:
        raise ValueError("expected a non-empty release service matrix")
    for entry in matrix:
        name, context = entry["name"], entry["context"]
        if not all(isinstance(value, str) and value and not any(c.isspace() for c in value)
                   for value in (name, context)):
            raise ValueError("each release requires a name and build context")
        print(name, context, sep="\t")
except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as error:
    sys.exit(f"Cannot read release service matrix: {error}")
PY
)"

passed=0 failed=0
while IFS=$'\t' read -r service context; do
  dockerfile="$root/$context/Dockerfile"
  if [[ ! -f "$dockerfile" ]]; then
    printf 'FAIL %s (%s/Dockerfile)\n  Dockerfile missing\n' "$service" "$context"
    ((failed+=1))
  elif output="$(cd "$root" && "$here/scripts/dockerfile-policy-check.sh" "$context/Dockerfile" 2>&1)"; then
    printf 'PASS %s (%s/Dockerfile)\n' "$service" "$context"
    ((passed+=1))
  else
    printf 'FAIL %s (%s/Dockerfile)\n%s\n' "$service" "$context" "$output"
    ((failed+=1))
  fi
done <<< "$matrix"

printf 'Release Dockerfiles: %d passed, %d failed (%d total)\n' "$passed" "$failed" "$((passed + failed))"
((failed == 0))
