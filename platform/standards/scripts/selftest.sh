#!/usr/bin/env bash
# Prove the gate passes a compliant service and fails each broken rule.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
ex="$here/examples/sample-service"
repo=599083837640.dkr.ecr.us-east-1.amazonaws.com/otterworks/sample-service
fail=0
expect() { # expect <pass|fail> <rule-id or -> <label> <helm args...>
  want="$1"; rule="$2"; label="$3"; shift 3
  out="$(POST_RENDER="${POST_RENDER:-}" "$here/scripts/policy-check.sh" "$ex" "$repo" "$@" 2>&1)"; rc=$?
  if [[ "$want" == pass && $rc -eq 0 ]] || [[ "$want" == fail && $rc -ne 0 && "$out" == *"$rule"* ]]; then
    echo "ok   $label"
  else
    echo "FAIL $label (rc=$rc)"; echo "$out" | sed 's/^/     /'; fail=1
  fi
}
expect pass -        "compliant sample-service"          t1
expect fail PROBE-01 "probes disabled"                    t1 --set probes.enabled=false
expect fail REG-01   "image outside the approved registry" t1 --set image.repository=docker.io/library/nginx
expect fail REG-02   "latest tag"                          latest
POST_RENDER="$here/tests/root-post-renderer.sh" expect fail SEC-01 "runAsNonRoot overridden" t1
expect fail SECRET-01 "password as a literal env value"    t1 --set env.DB_PASSWORD=hunter22
expect fail RES-01   "limits removed"                      t1 --set resources.limits=null
POST_RENDER="$here/tests/strip-label-post-renderer.sh" expect fail LABEL-01 "label stripped" t1
tmp="$(mktemp -d)" || exit 1
trap 'rm -rf "$tmp"' EXIT
cp "$ex/Dockerfile" "$tmp/Dockerfile.bad"
sed -i 's#python:3.12-slim@sha256:[0-9a-f]*$#python:3.12-slim#; s#^USER 10001#USER root#' "$tmp/Dockerfile.bad"
out="$(conftest test --no-color --parser dockerfile --policy "$here/policy/conftest" --data "$here/base-images.yaml" \
     --namespace platform.dockerfile "$tmp/Dockerfile.bad" 2>&1)"
if [[ "$out" == *BASE-01* && "$out" == *BASE-02* ]]; then echo "ok   unpinned base and root user"; else echo "FAIL unpinned base"; fail=1; fi

expect_dockerfile() {
  local want="$1" label="$2" result rc
  shift 2
  printf '%s\n' "$@" > "$tmp/Dockerfile"
  result="$(conftest test --no-color --parser dockerfile --policy "$here/policy/conftest" \
    --data "${catalog:-$here/base-images.yaml}" --namespace platform.dockerfile "$tmp/Dockerfile" 2>&1)"
  rc=$?
  if [[ "$want" == pass && $rc -eq 0 ]] || [[ "$want" != pass && $rc -eq 1 && "$result" == *"$want"* ]]; then
    echo "ok   $label"
  else
    echo "FAIL $label (rc=$rc)"
    printf '%s\n' "$result"
    fail=1
  fi
}

runtime="$(sed -n '1s/^FROM \([^ ]*\).*$/\1/p' "$ex/Dockerfile")"
builder="$(sed -n 's/^    image: \(docker.io\/library\/maven:3.9-eclipse-temurin-8@.*\)/\1/p' "$here/base-images.yaml")"
expect_dockerfile pass "earlier runtime alias chain, build-only stage, and numeric uid:gid" \
  "FROM $builder AS builder" "FROM $runtime AS Runtime" 'FROM runtime AS middle' \
  'FROM middle' 'USER 10001:10001'
expect_dockerfile BASE-01 "forward stage alias is not approved" \
  'FROM future' "FROM $runtime AS future" 'USER 10001'
expect_dockerfile BASE-01 "self-referential stage alias is not approved" \
  'FROM loop AS loop' 'USER 10001'
sed "s|$runtime|${runtime%@*}|" "$here/base-images.yaml" > "$tmp/unpinned.yaml"
catalog="$tmp/unpinned.yaml" expect_dockerfile BASE-01 "unpinned FROM is denied even when listed" \
  "FROM ${runtime%@*}" 'USER 10001'
expect_dockerfile BASE-01 "unapproved digest is denied" \
  "FROM ${runtime%?}0" 'USER 10001'
expect_dockerfile BASE-03 "a build-only base cannot be the final stage" \
  "FROM $builder" 'USER 10001'
expect_dockerfile BASE-03 "a build-only alias cannot be the final stage" \
  "FROM $builder AS build" 'FROM build AS middle' 'FROM middle' 'USER 10001'
expect_dockerfile BASE-02 "a final stage must declare USER" \
  "FROM $runtime AS first" 'USER 10001' 'FROM first'
expect_dockerfile BASE-02 "the last USER must not be uid zero" \
  "FROM $runtime" 'USER 10001' 'USER 000:10001'
expect_dockerfile BASE-02 "a positive non-decimal UID is not accepted" \
  "FROM $runtime" 'USER +10001'
expect_dockerfile BASE-02 "a UID outside Docker's valid range is not accepted" \
  "FROM $runtime" 'USER 4294967296'
expect_dockerfile SECRET-04 "credential names are denied in image config" \
  "FROM $runtime" 'ENV API_KEY=placeholder' 'USER 10001'
exit $fail
