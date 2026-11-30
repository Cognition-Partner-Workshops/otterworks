# Fleet capacity envelope — bounded local kind comparison

This covers **criterion 6 only** of the fleet readiness standard: CPU, restarts, p95 latency, replica readiness and HPA behavior under the same bounded load before and after. A pass here is not a Kubernetes 1.35 readiness approval. The workloads serve a synthetic HTTP fixture, not the estate services. No live EKS data or recorded AWS telemetry was used as load evidence.

## Method and commands

The run used the `demo-devops` fixture at `95273d7c5ce14ced2f4d43e5376edf76262292eb` on kind `devops-20261128-1-34` (Kubernetes v1.34.3), namespace `devops-fleet`. The setup script installs the committed local observed overlays and Metrics Server. After setup, no rollout, convergence, scaling command, or shared add-on change took place during either capture.

```sh
python3 -m pip install -r platform/standards/fleet/requirements.txt
demos/devops/kind/up.sh
bash demos/devops/evidence/load/run.sh
demos/devops/kind/down.sh
kind get clusters
```

The run script writes new captures to a fresh temporary directory by default, leaving the archived captures linked below untouched. Pass an output directory as its first argument to choose where to save new captures.

The [run script](load/run.sh) uses the repository's [load runner](../../../platform/standards/fleet/load_compare.py). It sends 48 GETs to `/work` per phase at 3/s, concurrency 2, timeout 4s, with 2s CPU sampling, as specified by the [fixed profile](../fixtures/load-profile.json). Captures are sequential, with 30s between the first and second captures on each workload. Because this sweep does not introduce a change, **before / after are repeat captures on the same observed local state**, not evidence of a fix or a rollout. For each pair, both phases use the same loopback port-forward to one Ready pod. CPU is sampled across all pods owned by the Deployment; this is not a test of Service load balancing or saturation across replicas.

The load gate requires p95 **≤ 200 ms**, **zero failed requests**, and available CPU samples. To pass the full envelope, sampled Deployment CPU must also remain within the configured CPU request per replica × desired replicas, with no added restarts, replaced pods or replica excursion, all configured replicas Ready, and no HPA indication that demand needs capacity beyond the configured bounds. A passing load-runner exit alone does not clear the full envelope. CPU is sampled, not a continuous maximum; latency p95 covers successful responses only. [Run output](load/outputs.txt) shows the underlying command exits; [boundary snapshots](load/state.jsonl) preserve observed requests, pods, readiness, PDBs and HPA state at the start and end of each phase.

## Before / after envelope verdict

All phases completed 48 requests with zero failures. Each row lists before / after in that order.

| Workload (raw comparison) | p95 ms | Peak CPU m / request envelope | Added restarts | Ready / actual pods (desired) | HPA | Envelope |
| --- | --- | --- | --- | --- | --- | --- |
| [api-gateway](load/api-gateway.json) | 18.296 / 18.190 | 68.331 / 43.021; 100m (1 × 100m) | 0 / 1 | 1/2 both (1) | None | **RED / RED** |
| [auth-service](load/auth-service.json) | 17.296 / 17.849 | 35.404 / 31.917; 100m (1 × 100m) | 0 / 0 | 1/1 both (1) | None | PASS / PASS |
| [collab-service](load/collab-service.json) | 18.020 / 18.666 | 14.264 / 0.940; 320m observed (1 × 320m); 100m desired | 0 / 0 | 1/1 both (1) | None | PASS / PASS on observed request; rollout held |
| [document-service](load/document-service.json) | 18.084 / 22.308 | 43.423 / 43.085; 200m (2 × 100m) | 0 / 0 | 2/2 both (2) | None | PASS / PASS |
| [file-service](load/file-service.json) | 17.350 / 17.481 | 17.830 / 25.476; 100m (1 × 100m) | 0 / 0 | 1/1 both (1) | None | PASS / PASS |
| [search-service](load/search-service.json) | 2100.027 / 2000.589 | 25.022 / 24.387; 20m (1 × 20m) | 0 / 0 | 1/1 both (1) | Current and desired 1; min/max 1; `ScalingLimited=True` (`TooManyReplicas`) at both captures' ends | **RED / RED** |

- **api-gateway:** The 1 Ready local pod served all load; the second pod was unready in both phases and restarted once during the after capture. The HTTP gate passing is not a capacity pass. Keep the 1.35 hold; this run does not requalify live rev 3.
- **collab-service:** Keep the observed 320m and missing owner label unchanged. Recommend keeping convergence held pending an owner decision on ownership and the 100m desired request.
- **document-service:** The PDB allowed zero disruptions. Keep the maintenance-window requirement for any future restart; none was needed.
- **search-service:** Approximately 10× the latency ceiling and over the 20m CPU request in both captures, near the 25m CPU limit. HPA had a 70% CPU target and could not add a replica. Keep this wave blocked as decided; no capacity fix was attempted.

## Ownership and rollback record

The remembered last known-good for **each of the six workloads** is Git [`74421355a6b2df82b2f3d984ffdfdfffa9c8aac2`](https://github.com/Cognition-Partner-Workshops/otterworks/commit/74421355a6b2df82b2f3d984ffdfdfffa9c8aac2), Helm revision **1**. That is the rollback reference, not an action taken during this check.

| Workload | Owner | Restart constraint |
| --- | --- | --- |
| api-gateway | platform-edge | Rolling update only, retaining at least one Ready replica. The separately reported live recovery restored Helm rev 1 as rev 3; this local fixture remained on its observed rev 2 overlay. |
| auth-service | identity | No extra restart constraint. |
| collab-service | collaboration (desired; owner label absent in the observed copy) | No extra restart constraint declared; keep the deployment held for an owner decision, do not converge. |
| document-service | content | Restart only in an approved maintenance window (PDB `minAvailable: 2`); no restart needed or performed for this test. |
| file-service | storage | No extra restart constraint declared here; the `policy/v1` PDB change is separate ([PR #3421](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3421)). |
| search-service | search | No extra restart constraint declared; capacity stays RED this cycle by owner decision, no fix. |

## Local api-gateway readiness corroboration

After the before capture, the unready local rev 2 pod still returned HTTP 404 for both probes. This is not a regression on the separately restored live release.

```sh
kubectl --context kind-devops-20261128-1-34 -n devops-fleet get events \
  --field-selector involvedObject.name=api-gateway-55b4df567b-bpn64 -o json |
  jq -r '.items[] | select(.reason == "Unhealthy") | [.type,.reason,.message] | @tsv' |
  sort -u
```

```text
Warning  Unhealthy  Liveness probe failed: HTTP probe failed with statuscode: 404
Warning  Unhealthy  Readiness probe failed: HTTP probe failed with statuscode: 404
```

## Cleanup

`demos/devops/kind/down.sh && kind get clusters` returned:

```text
Deleting cluster "devops-20261128-1-34" ...
Deleted nodes: ["devops-20261128-1-34-control-plane"]
No kind clusters found.
```
