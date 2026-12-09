#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

is_valid_port() {
  local val="$1"
  [[ "$val" =~ ^[0-9]+$ ]] && (( 10#$val >= 1 && 10#$val <= 65535 ))
}

yaml_top_level_scalar() {
  local file="$1" key="$2"
  awk -v key="$key" '
    $0 ~ "^" key ":[[:space:]]*" {
      val = $0
      sub("^" key ":[[:space:]]*", "", val)
      sub(/[[:space:]]+#.*$/, "", val)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      gsub(/^["'\'']|["'\'']$/, "", val)
      print val
      exit
    }
  ' "$file"
}

yaml_section_scalar() {
  local file="$1" section="$2" key="$3"
  awk -v section="$section" -v key="$key" '
    BEGIN { in_section = 0; section_indent = -1 }
    $0 ~ "^" section ":[[:space:]]*\\{" {
      line = $0
      sub("^" section ":[[:space:]]*\\{", "", line)
      sub(/#.*$/, "", line)
      sub(/\}[[:space:]]*$/, "", line)
      n = split(line, pairs, /,/)
      for (i = 1; i <= n; i++) {
        p = pairs[i]
        gsub(/^[[:space:]]+|[[:space:]]+$/, "", p)
        if (p ~ "^" key "[[:space:]]*:[[:space:]]*") {
          val = p
          sub("^" key "[[:space:]]*:[[:space:]]*", "", val)
          gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
          gsub(/^["'\'']|["'\'']$/, "", val)
          print val
          exit
        }
      }
      in_section = 0
      next
    }
    $0 ~ "^" section ":[[:space:]]*(#.*)?$" {
      in_section = 1
      section_indent = -1
      next
    }
    in_section {
      if ($0 ~ /^[[:space:]]*(#.*)?$/) next
      if ($0 ~ /^[^[:space:]]/) {
        in_section = 0
        next
      }
      match($0, /^[[:space:]]*/)
      indent = RLENGTH
      if (section_indent == -1) {
        section_indent = indent
      }
      if (indent == section_indent && $0 ~ "^[[:space:]]*" key ":[[:space:]]*") {
        val = $0
        sub("^[[:space:]]*" key ":[[:space:]]*", "", val)
        sub(/[[:space:]]+#.*$/, "", val)
        gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
        gsub(/^["'\'']|["'\'']$/, "", val)
        print val
        exit
      }
    }
  ' "$file"
}

extract_dockerfile_expose_ports() {
  local file="$1"
  awk '
    BEGIN { stage = 0 }
    tolower($0) ~ /^[[:space:]]*from[[:space:]]+/ {
      line = $0
      sub(/^[[:space:]]*[Ff][Rr][Oo][Mm][[:space:]]+/, "", line)
      sub(/[[:space:]]+#.*$/, "", line)
      n = split(line, toks, /[[:space:]]+/)
      idx = 1
      while (idx <= n && toks[idx] ~ /^--/) idx++
      base = (idx <= n) ? tolower(toks[idx]) : ""
      alias = ""
      if (idx + 2 <= n && tolower(toks[idx + 1]) == "as") {
        alias = tolower(toks[idx + 2])
      }
      stage++
      stage_count[stage] = 0
      if (base != "" && (base in stage_idx)) {
        parent = stage_idx[base]
        for (i = 1; i <= stage_count[parent]; i++) {
          p = stage_ports[parent, i]
          if (!((stage, p) in stage_seen)) {
            stage_seen[stage, p] = 1
            stage_ports[stage, ++stage_count[stage]] = p
          }
        }
      }
      if (alias != "") {
        stage_idx[alias] = stage
      }
      next
    }
    tolower($0) ~ /^[[:space:]]*expose[[:space:]]+/ {
      line = $0
      sub(/^[[:space:]]*[Ee][Xx][Pp][Oo][Ss][Ee][[:space:]]+/, "", line)
      sub(/[[:space:]]+#.*$/, "", line)
      n = split(line, toks, /[[:space:]]+/)
      for (i = 1; i <= n; i++) {
        p = toks[i]
        if (p != "" && !((stage, p) in stage_seen)) {
          stage_seen[stage, p] = 1
          stage_ports[stage, ++stage_count[stage]] = p
        }
      }
    }
    END {
      for (i = 1; i <= stage_count[stage]; i++) {
        print stage_ports[stage, i]
      }
    }
  ' "$file"
}

array_contains() {
  local needle="$1"
  shift
  local item
  for item in "$@"; do
    if [[ "$item" == "$needle" ]]; then
      return 0
    fi
  done
  return 1
}

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "${script_dir}/catalog.sh"

if [[ -n "${DELIVERY_REPO_ROOT:-}" ]]; then
  [[ -d "${DELIVERY_REPO_ROOT}" ]] || fail "DELIVERY_REPO_ROOT does not exist: ${DELIVERY_REPO_ROOT}"
  repo_root="$(cd -- "${DELIVERY_REPO_ROOT}" && pwd)"
else
  repo_root="$(cd -- "${script_dir}/../.." && pwd)"
fi

DELIVERY_DIR="${repo_root}/platform/delivery"
catalog_file="${DELIVERY_DIR}/services.json"
[[ -f "$catalog_file" ]] || fail "Missing delivery catalog: ${catalog_file}"

INFRA_CHART_ALLOWLIST=(
  postgres
  db2-archive
  oracle-archive
  migration-job
)

NON_DEPLOYABLE_SOURCE_ALLOWLIST=(
  "services/legacy-billing"
  "services/billing-service"
  "services/legacy-portal"
  "frontend/workbench"
)

REQUIRED_CORE_SERVICES=(
  api-gateway
  auth-service
  file-service
  document-service
  web-app
)

# 1. Catalog schema and uniqueness
jq -e 'type == "array" and length > 0' "$catalog_file" >/dev/null 2>&1 \
  || fail "${catalog_file}: must be a non-empty JSON array"

schema_errors="$(jq -r '
  def entry_errors:
    to_entries[] | .key as $i | .value as $s |
    (($s.name // "entry[\($i)]") | tostring) as $svc |
    if ($s | type) != "object" then
      "\($svc): catalog entry must be a JSON object"
    else
      (($s | keys) - ["name", "context", "port", "core", "jvm"]) as $extra |
      (if ($extra | length) > 0 then
        "\($svc): disallowed keys in services.json: \($extra | join(", "))"
       else empty end),
      (if ($s.name | type) != "string"
          or ($s.name | test("^[a-z][a-z0-9]*(-[a-z0-9]+)*$") | not)
          or ($s.name | length) > 63 then
        "\($svc): invalid DNS-label name \($s.name | tojson) (expected ^[a-z][a-z0-9]*(-[a-z0-9]+)*$, <=63 chars)"
       else empty end),
      (if $s.name == "changes" or $s.name == "deployable" then
        "\($svc): reserved service name \($s.name | tojson) is forbidden"
       else empty end),
      (if ($s.context | type) != "string"
          or ($s.context | test("^(services|frontend)(/[a-zA-Z0-9_-]+)+$") | not) then
        "\($svc): invalid context \($s.context | tojson) (expected ^(services|frontend)(/[a-zA-Z0-9_-]+)+$)"
       else empty end),
      (if ($s | has("port")) then
        if ($s.port | type) != "number"
            or ($s.port != ($s.port | floor))
            or $s.port < 1 or $s.port > 65535 then
          "\($svc): invalid port \($s.port | tojson) (expected integer 1-65535)"
        else empty end
       else empty end),
      (if ($s.context | type) == "string"
          and ($s.context | startswith("services/"))
          and (($s | has("port")) | not) then
        "\($svc): backend service (\($s.context)) must define integer port in services.json"
       else empty end),
      (if ($s.context | type) == "string"
          and ($s.context | startswith("frontend/"))
          and ($s | has("port")) then
        "\($svc): frontend service (\($s.context)) must omit port in services.json (got \($s.port))"
       else empty end),
      (if ($s | has("core")) and (($s.core | type) != "boolean") then
        "\($svc): core must be a boolean (got \($s.core | type))"
       else empty end),
      (if ($s | has("jvm")) and (($s.jvm | type) != "boolean") then
        "\($svc): jvm must be a boolean (got \($s.jvm | type))"
       else empty end)
    end;

  def uniqueness_errors:
    [.[] | select(type == "object")] |
    (group_by(.name)[] | select(length > 1)
      | "duplicate service name \(.[0].name | tojson) in services.json"),
    (group_by(.context)[] | select(length > 1)
      | "duplicate context \(.[0].context | tojson) in services.json (services: \(map(.name) | join(", ")))"),
    ([.[] | select(has("port"))] | group_by(.port)[] | select(length > 1)
      | "duplicate port \(.[0].port) in services.json (services: \(map(.name) | join(", ")))");

  entry_errors, uniqueness_errors
' "$catalog_file")"

if [[ -n "$schema_errors" ]]; then
  echo "$schema_errors" >&2
  exit 1
fi

jq -e 'any(.[]; .core == true)' "$catalog_file" >/dev/null \
  || fail "${catalog_file}: at least one service must declare core: true"

# 2. Load catalog via catalog.sh and check catalog.sh invariants
delivery_catalog_load || fail "delivery_catalog_load failed for ${catalog_file}"

expected_services="$(jq -r '.[].name' "$catalog_file")"
actual_services="$(printf '%s\n' "${ALL_SERVICES[@]}")"
[[ "$actual_services" == "$expected_services" ]] \
  || fail "ALL_SERVICES from delivery_catalog_load does not match services.json order/count"

declare -A REGISTERED_CONTEXTS=()
for service in "${ALL_SERVICES[@]}"; do
  REGISTERED_CONTEXTS[${BUILD_CONTEXT[$service]}]="$service"
done

# Allowlist entries must be mutually exclusive with services.json
for allowed_chart in "${INFRA_CHART_ALLOWLIST[@]}"; do
  if [[ -n "${BUILD_CONTEXT[$allowed_chart]+x}" ]]; then
    fail "${allowed_chart}: appears in both services.json and the non-deployable Helm chart allowlist"
  fi
done

for allowed_src in "${NON_DEPLOYABLE_SOURCE_ALLOWLIST[@]}"; do
  if [[ -n "${REGISTERED_CONTEXTS[$allowed_src]+x}" ]]; then
    fail "${allowed_src}: appears in both services.json (service '${REGISTERED_CONTEXTS[$allowed_src]}') and the non-deployable source dir allowlist"
  fi
done

# Verify CONTAINER_PORT and JVM_SERVICE parity with services.json
while IFS=$'\t' read -r svc ctx port jvm; do
  if [[ "$ctx" == services/* ]]; then
    [[ "${CONTAINER_PORT[$svc]:-}" == "$port" ]] \
      || fail "${svc}: CONTAINER_PORT mismatch (expected ${port}, got ${CONTAINER_PORT[$svc]:-<unset>})"
  else
    [[ -z "${CONTAINER_PORT[$svc]+x}" ]] \
      || fail "${svc}: frontend service must not set CONTAINER_PORT (got ${CONTAINER_PORT[$svc]})"
  fi

  if [[ "$jvm" == "true" ]]; then
    [[ "${JVM_SERVICE[$svc]:-}" == "1" ]] \
      || fail "${svc}: JVM_SERVICE expected 1 for jvm=true (got ${JVM_SERVICE[$svc]:-<unset>})"
  else
    [[ -z "${JVM_SERVICE[$svc]+x}" ]] \
      || fail "${svc}: JVM_SERVICE must be unset when jvm!=true (got ${JVM_SERVICE[$svc]})"
  fi
done < <(jq -r '.[] | [.name, .context, ((.port // "-") | tostring), ((.jvm // false) | tostring)] | @tsv' "$catalog_file")

# Verify PROFILE_CORE_SERVICES parity, required core set, and admin-service exclusion
expected_core="$(jq -r '.[] | select(.core == true) | .name' "$catalog_file")"
actual_core="$(printf '%s\n' "${PROFILE_CORE_SERVICES[@]}")"
[[ "$actual_core" == "$expected_core" ]] \
  || fail "PROFILE_CORE_SERVICES does not match core==true entries in services.json"

for req_core in "${REQUIRED_CORE_SERVICES[@]}"; do
  array_contains "$req_core" "${PROFILE_CORE_SERVICES[@]}" \
    || fail "PROFILE_CORE_SERVICES is missing required core service '${req_core}'"
done

if array_contains "admin-service" "${PROFILE_CORE_SERVICES[@]}"; then
  fail "PROFILE_CORE_SERVICES must exclude 'admin-service'"
fi

# Verify delivery_matrix behavior
matrix="$(delivery_matrix)"
[[ "$(jq -r '.[].name' <<< "$matrix")" == "$expected_services" ]] \
  || fail "delivery_matrix (no args) does not match ALL_SERVICES"
[[ "$(delivery_matrix '["deployable"]')" == '[]' ]] \
  || fail "delivery_matrix '[\"deployable\"]' expected '[]'"
[[ "$(delivery_matrix '["web-app","deployable"]')" == "[{\"name\":\"web-app\",\"context\":\"${BUILD_CONTEXT[web-app]}\"}]" ]] \
  || fail "delivery_matrix failed to filter subset '[\"web-app\",\"deployable\"]'"

# Verify delivery_filters coverage for every service and deployable key
filters="$(delivery_filters)"
for service in "${ALL_SERVICES[@]}"; do
  ctx="${BUILD_CONTEXT[$service]}"
  jq -e --arg s "$service" --arg c "$ctx" \
    '.[$s] == [$c + "/**", "platform/delivery/services.json"]' <<< "$filters" >/dev/null \
    || fail "${service}: delivery_filters entry does not match [\"${ctx}/**\", \"platform/delivery/services.json\"]"
done
jq -e '(.deployable | type == "array")
  and (.deployable | index("platform/delivery/services.json") != null)
  and (.deployable | index("platform/delivery/catalog.sh") != null)' <<< "$filters" >/dev/null \
  || fail "delivery_filters deployable key must include platform/delivery/services.json and platform/delivery/catalog.sh"

# 3. Forward completeness and port consistency per catalog service
for service in "${ALL_SERVICES[@]}"; do
  ctx="${BUILD_CONTEXT[$service]}"
  dockerfile="${repo_root}/${ctx}/Dockerfile"
  chart_file="${repo_root}/infrastructure/helm/${service}/Chart.yaml"
  values_file="${repo_root}/infrastructure/helm/${service}/values.yaml"

  [[ -f "$dockerfile" ]] \
    || fail "${service}: missing Dockerfile at ${ctx}/Dockerfile"
  [[ -f "$chart_file" ]] \
    || fail "${service}: missing Helm Chart.yaml at infrastructure/helm/${service}/Chart.yaml"
  [[ -f "$values_file" ]] \
    || fail "${service}: missing Helm values.yaml at infrastructure/helm/${service}/values.yaml"

  chart_name="$(yaml_top_level_scalar "$chart_file" "name")"
  [[ "$chart_name" == "$service" ]] \
    || fail "${service}: infrastructure/helm/${service}/Chart.yaml name mismatch (expected '${service}', got '${chart_name:-<unset>}')"

  chart_type="$(yaml_top_level_scalar "$chart_file" "type")"
  [[ "$chart_type" == "application" ]] \
    || fail "${service}: infrastructure/helm/${service}/Chart.yaml type mismatch (expected 'application', got '${chart_type:-<unset>}')"

  mapfile -t expose_ports < <(extract_dockerfile_expose_ports "$dockerfile")
  if (( ${#expose_ports[@]} == 0 )); then
    fail "${service}: ${ctx}/Dockerfile does not declare an EXPOSE port"
  elif (( ${#expose_ports[@]} > 1 )); then
    fail "${service}: ${ctx}/Dockerfile declares multiple EXPOSE ports (${expose_ports[*]}), expected a single numeric port"
  fi
  expose_port="${expose_ports[0]}"
  is_valid_port "$expose_port" \
    || fail "${service}: ${ctx}/Dockerfile EXPOSE port '${expose_port}' is not a valid integer (1-65535)"

  svc_port="$(yaml_section_scalar "$values_file" "service" "port")"
  target_port="$(yaml_section_scalar "$values_file" "service" "targetPort")"
  hc_port="$(yaml_section_scalar "$values_file" "healthCheck" "port")"
  mon_port="$(yaml_section_scalar "$values_file" "monitoring" "port")"

  is_valid_port "$svc_port" \
    || fail "${service}: infrastructure/helm/${service}/values.yaml service.port must be a valid integer (1-65535), got '${svc_port:-<unset>}'"
  is_valid_port "$target_port" \
    || fail "${service}: infrastructure/helm/${service}/values.yaml service.targetPort must be a valid integer (1-65535), got '${target_port:-<unset>}'"

  if [[ "$ctx" == services/* ]]; then
    catalog_port="${CONTAINER_PORT[$service]}"
    [[ "$expose_port" == "$catalog_port" ]] \
      || fail "${service}: Dockerfile EXPOSE port (${expose_port}) does not match services.json port (${catalog_port})"
    [[ "$target_port" == "$catalog_port" ]] \
      || fail "${service}: values.yaml service.targetPort (${target_port}) does not match services.json port (${catalog_port})"
    if [[ -n "$hc_port" && "$hc_port" != "$catalog_port" ]]; then
      fail "${service}: values.yaml healthCheck.port (${hc_port}) does not match services.json port (${catalog_port})"
    fi
    if [[ -n "$mon_port" && "$mon_port" != "$catalog_port" ]]; then
      fail "${service}: values.yaml monitoring.port (${mon_port}) does not match services.json port (${catalog_port})"
    fi
  else
    [[ "$svc_port" == "80" ]] \
      || fail "${service}: frontend values.yaml service.port must be 80 (got '${svc_port}')"
    [[ "$target_port" == "$expose_port" ]] \
      || fail "${service}: frontend values.yaml service.targetPort (${target_port}) does not match Dockerfile EXPOSE (${expose_port})"
    if [[ -n "$hc_port" && "$hc_port" != "$target_port" ]]; then
      fail "${service}: frontend values.yaml healthCheck.port (${hc_port}) does not match service.targetPort (${target_port})"
    fi
    if [[ -n "$mon_port" && "$mon_port" != "$target_port" ]]; then
      fail "${service}: frontend values.yaml monitoring.port (${mon_port}) does not match service.targetPort (${target_port})"
    fi
  fi
done

# 4. Reverse completeness: Helm charts
for chart_file in "${repo_root}"/infrastructure/helm/*/Chart.yaml; do
  chart_name="$(basename "$(dirname "$chart_file")")"
  if [[ -z "${BUILD_CONTEXT[$chart_name]+x}" ]] && ! array_contains "$chart_name" "${INFRA_CHART_ALLOWLIST[@]}"; then
    fail "infrastructure/helm/${chart_name}/Chart.yaml: Helm chart '${chart_name}' is neither registered in platform/delivery/services.json nor in the non-deployable infra chart allowlist"
  fi
done

# 5. Reverse completeness: buildable app source dirs
for top_dir in services frontend; do
  for dockerfile in "${repo_root}/${top_dir}"/*/Dockerfile; do
    rel_ctx="${top_dir}/$(basename "$(dirname "$dockerfile")")"
    if [[ -z "${REGISTERED_CONTEXTS[$rel_ctx]+x}" ]] && ! array_contains "$rel_ctx" "${NON_DEPLOYABLE_SOURCE_ALLOWLIST[@]}"; then
      fail "${rel_ctx}/Dockerfile: buildable directory '${rel_ctx}' is neither registered in platform/delivery/services.json nor in the non-deployable source allowlist"
    fi
  done
done

echo "Delivery catalog, drift checks, build selection, and deploy profiles passed (${#ALL_SERVICES[@]} services)"

# 6. Auto-invoke drift regression suite when running against the live repo
if [[ -z "${DELIVERY_REPO_ROOT:-}" && "${DELIVERY_SKIP_REGRESSION_TESTS:-}" != "1" && -f "${script_dir}/test-drift.sh" ]]; then
  DELIVERY_SKIP_REGRESSION_TESTS=1 bash "${script_dir}/test-drift.sh"
fi
