#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/../.." && pwd)"
check_script="${script_dir}/check.sh"

tmp_root="$(mktemp -d)"
trap 'rm -rf "$tmp_root"' EXIT

# Build a single minimal golden fixture mirroring the repo's catalog, Dockerfiles, and Helm charts.
golden_fixture="${tmp_root}/golden"
build_golden_fixture() {
  local dir name
  mkdir -p "${golden_fixture}/platform/delivery" \
    "${golden_fixture}/services" \
    "${golden_fixture}/frontend" \
    "${golden_fixture}/infrastructure/helm"

  cp "${repo_root}/platform/delivery/services.json" "${golden_fixture}/platform/delivery/services.json"

  for dir in "${repo_root}"/services/*/; do
    [[ -d "$dir" ]] || continue
    if [[ -f "${dir}Dockerfile" ]]; then
      name="$(basename "$dir")"
      mkdir -p "${golden_fixture}/services/${name}"
      cp "${dir}Dockerfile" "${golden_fixture}/services/${name}/Dockerfile"
    fi
  done

  for dir in "${repo_root}"/frontend/*/; do
    [[ -d "$dir" ]] || continue
    if [[ -f "${dir}Dockerfile" ]]; then
      name="$(basename "$dir")"
      mkdir -p "${golden_fixture}/frontend/${name}"
      cp "${dir}Dockerfile" "${golden_fixture}/frontend/${name}/Dockerfile"
    fi
  done

  for dir in "${repo_root}"/infrastructure/helm/*/; do
    [[ -d "$dir" ]] || continue
    if [[ -f "${dir}Chart.yaml" || -f "${dir}values.yaml" ]]; then
      name="$(basename "$dir")"
      mkdir -p "${golden_fixture}/infrastructure/helm/${name}"
      [[ -f "${dir}Chart.yaml" ]] && cp "${dir}Chart.yaml" "${golden_fixture}/infrastructure/helm/${name}/Chart.yaml"
      [[ -f "${dir}values.yaml" ]] && cp "${dir}values.yaml" "${golden_fixture}/infrastructure/helm/${name}/values.yaml"
    fi
  done
}

new_fixture() {
  local slug="$1"
  local dest="${tmp_root}/case-${slug}"
  cp -a "$golden_fixture" "$dest"
  printf '%s\n' "$dest"
}

edit_catalog() {
  local file="$1" filter="$2"
  jq "$filter" "$file" > "${file}.tmp"
  mv "${file}.tmp" "$file"
}

set_yaml_field() {
  local file="$1" section="$2" key="$3" value="$4"
  awk -v sec="${section}:" -v k="$key" -v val="$value" '
    /^[^[:space:]#]/ { in_sec = ($1 == sec) }
    in_sec && $0 ~ "^[[:space:]]+" k ":[[:space:]]*" {
      sub(k ":[[:space:]]*[^[:space:]#]+", k ": " val)
      updated = 1
    }
    { print }
    END { if (!updated) exit 1 }
  ' "$file" > "${file}.tmp"
  mv "${file}.tmp" "$file"
}

set_dockerfile_expose() {
  local file="$1" new_port="$2"
  awk -v p="$new_port" '
    /^EXPOSE[[:space:]]+/ { print "EXPOSE " p; updated = 1; next }
    { print }
    END { if (!updated) exit 1 }
  ' "$file" > "${file}.tmp"
  mv "${file}.tmp" "$file"
}

passed=0
failed=0

assert_pass() {
  local name="$1"
  shift
  local stdout_file="${tmp_root}/last.out"
  local stderr_file="${tmp_root}/last.err"
  local rc=0

  if "$@" >"$stdout_file" 2>"$stderr_file"; then
    rc=0
  else
    rc=$?
  fi

  if [[ "$rc" -eq 0 ]]; then
    echo "PASS: ${name}"
    passed=$((passed + 1))
  else
    echo "FAIL: ${name} (expected exit 0, got ${rc}; stderr: $(tr '\n' ' ' < "$stderr_file"))" >&2
    failed=$((failed + 1))
  fi
}

assert_fail() {
  local name="$1"
  local expected_pattern="$2"
  shift 2
  local stdout_file="${tmp_root}/last.out"
  local stderr_file="${tmp_root}/last.err"
  local rc=0

  if "$@" >"$stdout_file" 2>"$stderr_file"; then
    rc=0
  else
    rc=$?
  fi

  if [[ "$rc" -eq 0 ]]; then
    echo "FAIL: ${name} (expected non-zero exit, got 0)" >&2
    failed=$((failed + 1))
    return
  fi

  if [[ ! -s "$stderr_file" ]]; then
    echo "FAIL: ${name} (exited ${rc}, but stderr was empty)" >&2
    failed=$((failed + 1))
    return
  fi

  if grep -qiE "$expected_pattern" "$stderr_file"; then
    echo "PASS: ${name}"
    passed=$((passed + 1))
  else
    echo "FAIL: ${name} (exited ${rc}, stderr did not match /${expected_pattern}/: $(tr '\n' ' ' < "$stderr_file"))" >&2
    failed=$((failed + 1))
  fi
}

run_check_real() {
  DELIVERY_SKIP_REGRESSION_TESTS=1 bash "$check_script"
}

run_check_fixture() {
  local fx="$1"
  DELIVERY_SKIP_REGRESSION_TESTS=1 DELIVERY_REPO_ROOT="$fx" bash "$check_script"
}

build_golden_fixture

# 1. Baseline real repo passes
assert_pass "1. baseline real repo passes" run_check_real

# 2. Baseline isolated fixture passes
fx="$(new_fixture baseline)"
assert_pass "2. baseline isolated fixture passes" run_check_fixture "$fx"

# 3. Left-out service in catalog (audit-service deleted from services.json)
fx="$(new_fixture left-out-service)"
edit_catalog "${fx}/platform/delivery/services.json" 'map(select(.name != "audit-service"))'
assert_fail "3. left-out service in catalog (audit-service)" 'audit-service' run_check_fixture "$fx"

# 4. Unregistered Helm chart
fx="$(new_fixture unregistered-helm-chart)"
mkdir -p "${fx}/infrastructure/helm/rogue-service"
cat > "${fx}/infrastructure/helm/rogue-service/Chart.yaml" <<'EOF'
apiVersion: v2
name: rogue-service
description: Unregistered rogue chart
type: application
version: 0.1.0
appVersion: "0.1.0"
EOF
cat > "${fx}/infrastructure/helm/rogue-service/values.yaml" <<'EOF'
service:
  type: ClusterIP
  port: 8099
  targetPort: 8099
EOF
assert_fail "4. unregistered Helm chart (rogue-service)" 'rogue-service' run_check_fixture "$fx"

# 5a. Unregistered deployable backend app dir
fx="$(new_fixture unregistered-backend-dir)"
mkdir -p "${fx}/services/rogue-service"
cat > "${fx}/services/rogue-service/Dockerfile" <<'EOF'
FROM scratch
EXPOSE 8099
EOF
assert_fail "5a. unregistered backend app dir (services/rogue-service)" 'rogue-service' run_check_fixture "$fx"

# 5b. Unregistered deployable frontend app dir
fx="$(new_fixture unregistered-frontend-dir)"
mkdir -p "${fx}/frontend/rogue-ui"
cat > "${fx}/frontend/rogue-ui/Dockerfile" <<'EOF'
FROM scratch
EXPOSE 3099
EOF
assert_fail "5b. unregistered frontend app dir (frontend/rogue-ui)" 'rogue-ui' run_check_fixture "$fx"

# 6. Backend missing port in services.json
fx="$(new_fixture backend-missing-port)"
edit_catalog "${fx}/platform/delivery/services.json" 'map(if .name == "file-service" then del(.port) else . end)'
assert_fail "6. backend missing port (file-service)" 'file-service|port' run_check_fixture "$fx"

# 7. Duplicate catalog port
fx="$(new_fixture duplicate-port)"
edit_catalog "${fx}/platform/delivery/services.json" 'map(if .name == "audit-service" then .port = 8082 else . end)'
assert_fail "7. duplicate catalog port (8082)" '8082|duplicate|port|audit-service|file-service' run_check_fixture "$fx"

# 8. Mismatched catalog port vs Helm targetPort
fx="$(new_fixture helm-targetport-drift)"
set_yaml_field "${fx}/infrastructure/helm/file-service/values.yaml" service targetPort 9999
assert_fail "8. mismatched catalog port vs Helm targetPort (file-service)" 'file-service|targetPort|9999|8082' run_check_fixture "$fx"

# 9. Mismatched Dockerfile EXPOSE
fx="$(new_fixture dockerfile-expose-drift)"
set_dockerfile_expose "${fx}/services/file-service/Dockerfile" 9999
assert_fail "9. mismatched Dockerfile EXPOSE (file-service)" 'file-service|EXPOSE|9999|8082' run_check_fixture "$fx"

# 10. Mismatched Helm healthCheck.port
fx="$(new_fixture helm-healthcheck-port-drift)"
set_yaml_field "${fx}/infrastructure/helm/auth-service/values.yaml" healthCheck port 9999
assert_fail "10. mismatched Helm healthCheck.port (auth-service)" 'auth-service|healthCheck|9999|8081' run_check_fixture "$fx"

# 11. Frontend catalog port added
fx="$(new_fixture frontend-catalog-port)"
edit_catalog "${fx}/platform/delivery/services.json" 'map(if .name == "web-app" then .port = 3000 else . end)'
assert_fail "11. frontend catalog port added (web-app)" 'web-app|frontend|port|3000' run_check_fixture "$fx"

# 12a. Frontend targetPort drift
fx="$(new_fixture frontend-targetport-drift)"
set_yaml_field "${fx}/infrastructure/helm/web-app/values.yaml" service targetPort 3001
assert_fail "12a. frontend targetPort drift (web-app)" 'web-app|targetPort|3001|3000' run_check_fixture "$fx"

# 12b. Frontend public service.port drift
fx="$(new_fixture frontend-service-port-drift)"
set_yaml_field "${fx}/infrastructure/helm/web-app/values.yaml" service port 3000
assert_fail "12b. frontend public service.port drift (web-app)" 'web-app|service\.port|port|3000|80' run_check_fixture "$fx"

# 13. Backend public service.port=80 distinction passes
fx="$(new_fixture backend-service-port-80)"
set_yaml_field "${fx}/infrastructure/helm/audit-service/values.yaml" service port 80
assert_pass "13. backend public service.port=80 distinction passes (audit-service)" run_check_fixture "$fx"

# 14a. Deploy-profile invariant violation: removing core from auth-service
fx="$(new_fixture core-missing-auth)"
edit_catalog "${fx}/platform/delivery/services.json" 'map(if .name == "auth-service" then del(.core) else . end)'
assert_fail "14a. deploy-profile invariant violation (auth-service missing core)" 'auth-service|core|profile' run_check_fixture "$fx"

# 14b. Deploy-profile invariant violation: setting core=true on admin-service
fx="$(new_fixture core-includes-admin)"
edit_catalog "${fx}/platform/delivery/services.json" 'map(if .name == "admin-service" then .core = true else . end)'
assert_fail "14b. deploy-profile invariant violation (admin-service core=true)" 'admin-service|core|profile' run_check_fixture "$fx"

# 15a. Multi-stage Dockerfile inherits valid EXPOSE port from named base stage
fx="$(new_fixture multistage-inherit-valid)"
cat > "${fx}/services/file-service/Dockerfile" <<'EOF'
FROM debian:bookworm-slim AS runtime-base
EXPOSE 8082
FROM runtime-base AS final
CMD ["/app/file-service"]
EOF
assert_pass "15a. multi-stage Dockerfile inherits valid EXPOSE port (file-service)" run_check_fixture "$fx"

# 15b. Multi-stage Dockerfile inherits extra EXPOSE port alongside matching final-stage port
fx="$(new_fixture multistage-inherit-extra)"
cat > "${fx}/services/file-service/Dockerfile" <<'EOF'
FROM debian:bookworm-slim AS runtime-base
EXPOSE 9090
FROM runtime-base AS final
EXPOSE 8082
EOF
assert_fail "15b. multi-stage Dockerfile inherits extra EXPOSE port (file-service)" 'file-service|multiple EXPOSE|9090|8082' run_check_fixture "$fx"

# 15c. Multi-stage Dockerfile ignores independent builder EXPOSE port when runtime stage matches
fx="$(new_fixture multistage-independent-builder)"
cat > "${fx}/services/file-service/Dockerfile" <<'EOF'
FROM rust:1.80 AS builder
EXPOSE 9999
FROM debian:bookworm-slim AS final
EXPOSE 8082
EOF
assert_pass "15c. multi-stage Dockerfile ignores independent builder EXPOSE (file-service)" run_check_fixture "$fx"

# 15d. Multi-stage Dockerfile rejects builder-only EXPOSE when independent runtime stage omits EXPOSE
fx="$(new_fixture multistage-builder-only-expose)"
cat > "${fx}/services/file-service/Dockerfile" <<'EOF'
FROM rust:1.80 AS builder
EXPOSE 8082
FROM debian:bookworm-slim AS final
CMD ["/app/file-service"]
EOF
assert_fail "15d. multi-stage Dockerfile rejects builder-only EXPOSE (file-service)" 'file-service|EXPOSE' run_check_fixture "$fx"

echo "Delivery drift regression tests: ${passed} passed, ${failed} failed (total $((passed + failed)))"
[[ "$failed" -eq 0 ]]
