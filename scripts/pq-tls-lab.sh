#!/usr/bin/env bash
# ------------------------------------------------------------------------------
# OtterWorks - Per-Tenant Post-Quantum TLS Lab
#
# Plants the "before" state for DAST-TLS-NO-PQ-KEY-EXCHANGE on a SINGLE tenant:
# the tenant's hostnames negotiate classical key exchange only, while every
# other host on the shared ingress keeps the controller default (which offers
# the X25519MLKEM768 hybrid).
#
# How it is scoped: Traefik picks TLS options per SNI from the routers that
# serve that hostname, and falls back to the default options when two routers
# for one hostname disagree. So the tenant's hosts must be served ONLY by an
# IngressRoute that names a TLSOption in the tenant namespace. `plant` swaps
# the tenant's `tenant-ingress` Ingress for an equivalent IngressRoute;
# `reset` swaps it back. Nothing outside otterworks-<id> is read or written.
#
# A tenant redeploy recreates the Ingress, which silently returns the hosts to
# the default options (the site keeps working). Re-run `plant` after a redeploy.
#
# Usage:
#   ./scripts/pq-tls-lab.sh <ATTENDEE_ID> plant     # classical-only (probe: vulnerable)
#   ./scripts/pq-tls-lab.sh <ATTENDEE_ID> status
#   ./scripts/pq-tls-lab.sh <ATTENDEE_ID> reset     # back to the plain Ingress (probe: secure)
#
# KUBECTL overrides the kubectl command (e.g. KUBECTL="k3s kubectl" on the node).
# ------------------------------------------------------------------------------
set -euo pipefail

ID="${1:-}"
ACTION="${2:-}"
[ -n "${ID}" ] && [ -n "${ACTION}" ] || { echo "Usage: $0 <ATTENDEE_ID> <plant|status|reset>" >&2; exit 1; }
case "${ID}" in
  main) echo "refusing: t-main is the golden tenant and is never modified" >&2; exit 1 ;;
  *[!a-z0-9-]*) echo "refusing: '${ID}' is not a tenant id" >&2; exit 1 ;;
esac

read -r -a K <<<"${KUBECTL:-kubectl}"
NS="otterworks-${ID}"
INGRESS=tenant-ingress
ROUTE=tenant-ingress
OPTION=tenant-tls
BACKUP=pq-tls-lab-backup
CLASSICAL='["X25519","CurveP256","CurveP384"]'

k() { "${K[@]}" -n "${NS}" "$@"; }
"${K[@]}" get namespace "${NS}" >/dev/null

# "host service port" per Ingress rule; refuses shapes the IngressRoute would not reproduce.
ingress_rules() {
  local extra
  extra="$(k get ingress "${INGRESS}" -o go-template='{{range $k, $v := .metadata.annotations}}{{$k}}{{"\n"}}{{end}}' \
    | grep -v '^kubectl.kubernetes.io/' || true)"
  [ -z "${extra}" ] || { echo "refusing: ${INGRESS} carries annotations this script does not translate: ${extra}" >&2; return 1; }
  [ -z "$(k get ingress "${INGRESS}" -o jsonpath='{.spec.tls}')" ] || { echo "refusing: ${INGRESS} has its own tls block" >&2; return 1; }
  k get ingress "${INGRESS}" -o go-template='{{range .spec.rules}}{{if ne (len .http.paths) 1}}BAD{{end}}{{.host}} {{(index .http.paths 0).path}} {{(index .http.paths 0).backend.service.name}} {{(index .http.paths 0).backend.service.port.number}}{{"\n"}}{{end}}' \
    | while read -r host path svc port; do
        case "${host}" in BAD*) echo "refusing: a rule has more than one path" >&2; return 1 ;; esac
        [ "${path}" = "/" ] || { echo "refusing: rule for ${host} is not a '/' prefix" >&2; return 1; }
        echo "${host} ${svc} ${port}"
      done
}

route_hosts() { k get ingressroute "${ROUTE}" -o jsonpath='{range .spec.routes[*]}{.match}{"\n"}{end}' 2>/dev/null | sed -n 's/^Host(`\(.*\)`)$/\1/p'; }

# HTTPS status of each host's "/", one "host code" per line; empty when curl is absent.
host_codes() {
  command -v curl >/dev/null || return 0
  local host
  for host in "$@"; do
    echo "${host} $(curl -sk -m 10 -o /dev/null -w '%{http_code}' "https://${host}/" || true)"
  done
}

apply_option() {
  k apply -f - <<YAML
apiVersion: traefik.io/v1alpha1
kind: TLSOption
metadata:
  name: ${OPTION}
  labels: { otterworks.io/lab: pq-tls }
spec:
  curvePreferences: ${CLASSICAL}
YAML
}

case "${ACTION}" in
  plant)
    if k get ingress "${INGRESS}" >/dev/null 2>&1; then
      rules="$(ingress_rules)"
      [ -n "${rules}" ] || { echo "refusing: ${INGRESS} has no rules" >&2; exit 1; }
      # Clean, re-appliable copy of the Ingress, kept inside the tenant namespace.
      {
        printf 'apiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata:\n  name: %s\nspec:\n  ingressClassName: %s\n  rules:\n' \
          "${INGRESS}" "$(k get ingress "${INGRESS}" -o jsonpath='{.spec.ingressClassName}')"
        while read -r host svc port; do
          printf '    - host: %s\n      http:\n        paths:\n          - path: /\n            pathType: Prefix\n            backend:\n              service: { name: %s, port: { number: %s } }\n' "${host}" "${svc}" "${port}"
        done <<<"${rules}"
      } >"/tmp/${NS}-${INGRESS}.yaml"
      k create configmap "${BACKUP}" --from-file=ingress.yaml="/tmp/${NS}-${INGRESS}.yaml" --dry-run=client -o yaml | k apply -f -
      # shellcheck disable=SC2046
      before="$(host_codes $(awk '{print $1}' <<<"${rules}"))"
      apply_option
      {
        printf 'apiVersion: traefik.io/v1alpha1\nkind: IngressRoute\nmetadata:\n  name: %s\n  labels: { otterworks.io/lab: pq-tls }\nspec:\n  entryPoints: [websecure]\n  routes:\n' "${ROUTE}"
        while read -r host svc port; do
          printf '    - kind: Rule\n      match: Host(`%s`)\n      services:\n        - { name: %s, port: %s }\n' "${host}" "${svc}" "${port}"
        done <<<"${rules}"
        printf '  tls:\n    options: { name: %s, namespace: %s }\n' "${OPTION}" "${NS}"
      } | k apply -f -
      sleep 3
      k delete ingress "${INGRESS}"
      sleep 3
      # shellcheck disable=SC2046
      after="$(host_codes $(awk '{print $1}' <<<"${rules}"))"
      if [ "${before}" != "${after}" ]; then
        printf 'hosts answer differently after the swap; restoring the Ingress\nbefore:\n%s\nafter:\n%s\n' "${before}" "${after}" >&2
        k apply -f "/tmp/${NS}-${INGRESS}.yaml"
        k delete ingressroute "${ROUTE}" --ignore-not-found
        k delete tlsoption "${OPTION}" --ignore-not-found
        exit 1
      fi
    elif k get ingressroute "${ROUTE}" >/dev/null 2>&1; then
      apply_option   # already planted: re-pin classical after a demo fix
    else
      echo "neither Ingress nor IngressRoute '${INGRESS}' exists in ${NS}" >&2; exit 1
    fi
    echo "planted: ${NS} negotiates classical key exchange only"
    ;;
  status)
    k get ingress,ingressroute,tlsoption 2>&1 | grep -v '^$' || true
    echo "curvePreferences: $(k get tlsoption "${OPTION}" -o jsonpath='{.spec.curvePreferences}' 2>/dev/null || echo '(no TLSOption: controller default)')"
    ;;
  reset)
    if ! k get ingress "${INGRESS}" >/dev/null 2>&1; then
      k get configmap "${BACKUP}" -o jsonpath='{.data.ingress\.yaml}' | k apply -f -
      sleep 3
    fi
    k delete ingressroute "${ROUTE}" --ignore-not-found
    k delete tlsoption "${OPTION}" --ignore-not-found
    k delete configmap "${BACKUP}" --ignore-not-found
    echo "reset: ${NS} is back on the plain Ingress and the controller's default TLS options"
    ;;
  *) echo "Usage: $0 <ATTENDEE_ID> <plant|status|reset>" >&2; exit 1 ;;
esac
