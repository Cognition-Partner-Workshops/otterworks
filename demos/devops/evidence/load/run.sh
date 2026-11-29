#!/usr/bin/env bash
set -euo pipefail

evidence=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(git -C "$evidence" rev-parse --show-toplevel)
out=${1:-$(mktemp -d)}
mkdir -p "$out"
runner="$root/platform/standards/fleet/load_compare.py"
profile="$root/demos/devops/fixtures/load-profile.json"
context=kind-devops-20261128-1-34
namespace=devops-fleet
k=(kubectl --context "$context" --namespace "$namespace")
python=${PYTHON:-python3}
port=18081
pf=
scratch=$(mktemp -d)
stop_forward() {
  if [[ -n $pf ]]; then
    kill "$pf" 2>/dev/null || true
    wait "$pf" 2>/dev/null || true
    pf=
  fi
}
cleanup() {
  stop_forward
  rm -r "$scratch"
}
trap cleanup EXIT

snapshot() {
  "${k[@]}" get deployment,pod,hpa,pdb -o json | jq -c --arg app "$workload" --arg phase "$phase" --arg at "$1" '
    .items as $items | {
      workload: $app, phase: $phase, at: $at,
      deployment: ($items[] | select(.kind == "Deployment" and .metadata.name == $app) | {
        owner: .metadata.labels.owner, desired: .spec.replicas, ready: (.status.readyReplicas // 0),
        actual: (.status.replicas // 0), strategy: .spec.strategy.rollingUpdate,
        resources: [.spec.template.spec.containers[].resources]
      }),
      pods: [$items[] | select(.kind == "Pod" and .metadata.labels.app == $app) | {
        name: .metadata.name, uid: .metadata.uid, ready: any(.status.conditions[]?; .type == "Ready" and .status == "True"),
        restarts: ([.status.containerStatuses[]?.restartCount] | add // 0)
      }],
      hpa: [$items[] | select(.kind == "HorizontalPodAutoscaler" and .spec.scaleTargetRef.name == $app) | {
        min: .spec.minReplicas, max: .spec.maxReplicas, current: .status.currentReplicas,
        desired: .status.desiredReplicas, target: .spec.metrics, metrics: .status.currentMetrics,
        conditions: [.status.conditions[]? | {type, status, reason}]
      }],
      pdb: [$items[] | select(.kind == "PodDisruptionBudget" and .spec.selector.matchLabels.app == $app) | {
        minAvailable: .spec.minAvailable, disruptionsAllowed: .status.disruptionsAllowed
      }]
    }' >> "$out/state.jsonl"
}

: > "$out/state.jsonl"
"${k[@]}" version
helm --kube-context "$context" --namespace "$namespace" history api-gateway
for workload in api-gateway auth-service collab-service document-service file-service search-service; do
  pod=$("${k[@]}" get pods -l "app=$workload" -o json | jq -er '
    [.items[] | select(any(.status.conditions[]?; .type == "Ready" and .status == "True")) | .metadata.name] | sort | first')
  "${k[@]}" port-forward "pod/$pod" "$port:8080" --address 127.0.0.1 > "$scratch/forward.log" 2>&1 &
  pf=$!
  for ((i=0; i<50; i++)); do
    if rg -q '^Forwarding from 127\.0\.0\.1:' "$scratch/forward.log"; then break; fi
    if ! kill -0 "$pf" 2>/dev/null; then break; fi
    sleep 0.2
  done
  rg -q '^Forwarding from 127\.0\.0\.1:' "$scratch/forward.log" || {
    sed -n '1,10p' "$scratch/forward.log" >&2
    exit 2
  }
  printf '%s routed to %s\n' "$workload" "$pod"
  for phase in before after; do
    snapshot start
    rc=0
    "$python" "$runner" capture --profile "$profile" --context "$context" --namespace "$namespace" \
      --deployment "$workload" --url "http://127.0.0.1:$port/work" --json "$scratch/$phase.json" || rc=$?
    printf '%s %s capture exit %s\n' "$workload" "$phase" "$rc"
    if ((rc > 1)); then exit "$rc"; fi
    snapshot end
    if [[ $phase == before ]]; then sleep 30; fi
  done
  stop_forward
  rc=0
  "$python" "$runner" compare "$scratch/before.json" "$scratch/after.json" \
    --json "$out/$workload.json" || rc=$?
  printf '%s compare exit %s\n' "$workload" "$rc"
  if ((rc > 1)); then exit "$rc"; fi
done
