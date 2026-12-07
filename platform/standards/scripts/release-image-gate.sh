#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $0 [--policy-only [--baseline <commit>] | --rescan] <service> <context> | --static <Dockerfile>" >&2
  exit 2
}

mode=full
baseline=
if [[ "${1:-}" == --policy-only ]]; then
  mode=policy
  shift
  if [[ "${1:-}" == --baseline ]]; then
    [[ $# -ge 2 && "$2" =~ ^[0-9a-f]{40}$ ]] || usage
    baseline="$2"
    shift 2
  fi
fi
standards="$(cd "$(dirname "$0")/.." && pwd)"
if [[ "${1:-}" == --static ]]; then
  [[ $# == 2 ]] || usage
  mode=static
  root="$(git -C "$standards" rev-parse --show-toplevel)"
  dockerfile="$root/$2"
  [[ -f "$dockerfile" && "$(realpath "$dockerfile")" == "$dockerfile" ]] || {
    echo "Static check requires a regular Dockerfile at its repository path: $2" >&2
    exit 1
  }
  service="$2"
else
  if [[ "${1:-}" == --rescan ]]; then mode=rescan; shift; fi
  [[ $# == 2 && "$1" =~ ^[a-z0-9][a-z0-9-]*$ ]] || usage
  service="$1"
  context="$(realpath "$2")"
  dockerfile="$context/Dockerfile"
fi
tmp="$(mktemp -d)"
image=
cleanup() {
  if [[ -n "$image" ]]; then docker image rm "$image" >/dev/null 2>&1 || true; fi
  rm -rf "$tmp"
}
trap cleanup EXIT
data=()
if [[ "$mode" == static ]]; then
  jq -n --arg path "$service" '{guardrail_path: $path}' > "$tmp/dockerfile-path.json"
  data=(--data "$standards/dockerfile-exceptions.yaml" --data "$tmp/dockerfile-path.json")
fi

policy() {
  conftest test --no-color --parser dockerfile --namespace platform.dockerfile \
    --policy "$1/policy/conftest/dockerfile.rego" --data "$1/base-images.yaml" \
    "${data[@]}" --output "$2" "$dockerfile"
}

if [[ -n "$baseline" ]]; then
  rc=0
  policy "$standards" json > "$tmp/current.json" || rc=$?
  jq -r '.[] | (.failures[]?, .warnings[]?).msg' "$tmp/current.json"
  if (( rc == 0 )); then
    echo "$service: policy passed"
    exit 0
  fi
  (( rc == 1 )) || exit "$rc"
  prefix=platform/standards
  mkdir -p "$tmp/old/policy/conftest"
  for file in base-images.yaml policy/conftest/dockerfile.rego; do
    git -C "$standards" show "$baseline:$prefix/$file" > "$tmp/old/$file"
  done
  old_rc=0
  policy "$tmp/old" json > "$tmp/old.json" || old_rc=$?
  # Unchanged legacy violations do not force a fleet-wide reimage. New
  # denials (including for an already noncompliant file) are still fatal.
  if (( old_rc == 1 )) && jq -en --slurpfile current "$tmp/current.json" --slurpfile old "$tmp/old.json" '
    [$current[0][].failures[]?.msg] as $new |
    [$old[0][].failures[]?.msg] as $previous |
    ($new | length > 0) and
    ($new | all(test("^BASE-0[12] ") and (. as $msg | $previous | index($msg) != null)))
  ' > /dev/null; then
    echo "$service: unchanged legacy BASE-01/BASE-02 denials (policy audit only)"
    if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
      printf -- '- %s: unchanged legacy BASE-01/BASE-02 denials; no build or scan.\n' \
        "$service" >> "$GITHUB_STEP_SUMMARY"
    fi
    exit 0
  fi
  echo "$service: new policy denial or baseline could not be evaluated" >&2
  exit 1
fi

status=0
if [[ "$mode" != rescan ]]; then
  echo "== $service: Dockerfile policy"
  policy "$standards" stdout || status=1
  if [[ "$mode" == policy ]]; then exit "$status"; fi

  echo "== $service: hadolint"
  # Do not load cwd/user configs that could suppress a failing lint rule.
  printf 'ignored: []\n' > "$tmp/hadolint.yaml"
  hadolint --config "$tmp/hadolint.yaml" --disable-ignore-pragma "$dockerfile" || status=1
  if [[ "$mode" == static ]]; then exit "$status"; fi
fi

echo "== $service: build linux/amd64"
image="otterworks-release-guardrail:$service-$$"
docker buildx build --platform linux/amd64 --load --progress plain --tag "$image" "$context"

"$standards/scripts/release-image-scan.sh" docker "$image" "$service" || status=1
exit "$status"
