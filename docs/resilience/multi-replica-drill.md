# Phase 0 Sprint 2: core-service resilience drill

The core scope is the five-service profile in
[`platform/delivery/services.json`](../../platform/delivery/services.json).
The chart defaults, shared tenant replica pin, application code, and planted
demo defects are unchanged. Each chart's `values-resilience.yaml` is an
explicit opt-in, not a production rollout approval.

## What the profiles do

- Gateway, Auth, File, and Web: CPU HPA at 70% of request with 2–3 replicas,
  PDB allowing one unavailable replica, and RollingUpdate with
  `maxUnavailable: 0`. An optional memory-utilization target is also
  supported. Use Metrics API and ensure node/namespace headroom for max
  replicas plus rollout surge before opting in.
- The scheduler prefers spreading each release by zone and hostname
  (`maxSkew: 1`, `ScheduleAnyway`), with soft hostname anti-affinity.
  This permits rescheduling into surviving zones; it does not guarantee
  placement if zones are unlabeled or capacity is constrained.
- Gateway's limit is per process. The profile sets 50 requests/s per replica,
  versus 100 on a default single replica. The nominal sum matches at two
  replicas only; it can reach 150 at three, and uneven traffic can hit an
  individual bucket sooner. Do not enable this profile on shared traffic
  while exact rate-limit behavior is required.
- Document stays at one replica, without a PDB that would block eviction.
  Its profile uses `Recreate` to avoid overlapping replicas during rollout.
  Boot runs Alembic and starts the per-process stats rollup by default. A
  second replica is a no-go until the owners can safely coordinate both
  without fixing or concealing the planted `double-run` scenario on golden.

## Scope and method

Kubernetes v1.32.2 on a throwaway local kind cluster: one control plane and
three workers labeled `topology.kubernetes.io/zone=sim-{a,b,c}`, one per
zone. Metrics Server v0.7.2 served the Metrics API; its TLS verification
was disabled only for the kind kubelet certificates. Postgres and Redis
fixtures stayed on the control plane. The load generator dialed the
ClusterIP from the control-plane container so requests exercised Service
endpoint selection, not a single-pod port-forward. No shared environment
was contacted or disrupted.

Build the service Dockerfiles from their catalog contexts, load the images
into kind, and install the profiles. The drill used Docker Hub's public
mirror following upstream rate limiting, local image tags, disposable
backing services, service health probes, no ingress, and no tenant network
policies. Auth used local Postgres and 512 MiB requested / 1024 MiB maximum
memory; Document used its own database on the same disposable server.
Only apply the following examples with an explicit local kind kubeconfig:

```bash
export KUBECONFIG=/path/to/isolated-kind-kubeconfig
test "$(kubectl config current-context)" = kind-ow-resilience-1796849209 || exit 1
chart=infrastructure/helm/web-app
helm upgrade --install web-app "$chart" -n resilience \
  -f "$chart/values-resilience.yaml" \
  --set image.repository=ow-resilience-web-app,image.tag=drill \
  --set ingress.enabled=false,networkPolicy.enabled=false
kubectl -n resilience get pods -o wide
kubectl get nodes -L topology.kubernetes.io/zone
kubectl -n resilience get hpa,pdb --watch
```

Run the bounded `hey` workload against the release Service, counting
non-2xx responses and transport errors in the denominator. Correlate it
with HPA rescale events, ready replicas and placement before and after
disruption. An involuntary pod loss bypasses the PDB; a concurrent dry-run
Eviction request and the subsequent node drain exercise the PDB instead.

```bash
app=web-app
node=ow-resilience-1796849209-control-plane
service=$(kubectl -n resilience get svc "$app" \
  -o jsonpath='{.spec.clusterIP}:{.spec.ports[0].port}')
docker exec "$node" hey -z 70s -c 24 -q 115 -disable-keepalive "http://$service/"
kubectl -n resilience get events --field-selector reason=SuccessfulRescale
```

## Evidence

Helm v3.18.6 strict lint and manifest assertions passed for both renders of
all five charts. The five default `helm template` outputs were byte-identical
to base `06a4e85b8`; all six checked-in main/oncall/incident overrides for
these charts were also byte-identical with the single-replica pin and
monitoring API enabled. All five opt-in profiles passed the v1.32 server
dry run. A memory-only HPA render produced an 80% memory target and no CPU
target.

| Load against the actual images | Window | HTTP 2xx / attempts | p95 | HPA result |
| --- | ---: | ---: | ---: | --- |
| Gateway `GET /health` at 20 req/s | 75 s | 1,500 / 1,500 | 6.5 ms | Two ready in two zones; 4% CPU peak, no load-driven scale-out |
| Auth `POST /api/v1/auth/login` against a seeded fixture account | 90 s | 302 / 302 | 1.44 s | CPU-triggered 2 → 3, one ready pod per zone; CPU stayed near the limit under load |
| File `GET /health` on Service port 80 at ~3,357 req/s | 65 s | 218,214 / 218,214 | 2.0 ms | CPU-triggered 2 → 3, one ready pod per zone |
| Web `GET /` at ~1,431 req/s | 90 s | 128,791 / 128,791 | 6.8 ms | Two ready; stayed below the CPU target |
| Web `GET /` at ~2,396 req/s | 70 s | 167,757 / 167,757 | 17.7 ms | CPU-triggered 2 → 3, one ready pod per zone |
| Web `GET /` during forced loss of one pod at ~120 req/s | 40 s | 4,800 / 4,800 | 1.2 ms | Replacement returned to Ready; PDB returned to one allowed disruption |

Document returned `healthy` with its database connected, at the intended
single ready replica. In the Web pod-loss drill, the PDB dropped from one
allowed disruption to zero, and the Eviction subresource rejected the
dry-run request for a second replica:

```text
Error from server (TooManyRequests): Cannot evict pod as it would violate the pod's disruption budget.
```

In the zone drill, `kubectl cordon` plus
`kubectl drain --ignore-daemonsets --delete-emptydir-data` removed the only
worker in simulated zone A while traffic continued. The Eviction API
admitted one pod each for Gateway, Auth, File, and Web; all four recovered
their desired ready replica counts on zones B/C before zone A was
uncordoned. PDBs returned to one available disruption. Document and the
backing services were not on the drained worker.

| First zone-drain traffic window (55 s) | HTTP 2xx / attempts | Failure rate | p95 |
| --- | ---: | ---: | ---: |
| Gateway `GET /health` | 1,100 / 1,100 | 0% | 1.8 ms |
| Auth `GET /health` | 495 / 495 | 0% | 9.3 ms |
| Web `GET /` | 6,598 / 6,600 | 0.030% (two connection refusals) | 0.9 ms |

The first File load and zone traffic sampled the container port (8082)
instead of the Service port (80). Those timeouts are invalid measurement
data, not application errors. File readiness and eviction/replacement on
that drain were observed independently via the Kubernetes API. The File
retest on Service port 80 ran through a second zone-A drain: **1,800 /
1,800 HTTP 200** over 45 seconds, p95 **0.8 ms**. The zone-A replica was
evicted, its replacement became ready in a surviving zone, and the PDB
returned to one allowed disruption.

## Go/no-go by service

| Service | Call |
| --- | --- |
| Gateway | **No-go for shared traffic.** Two replicas and zone recovery worked at the exercised rate; no CPU-triggered scale-out was observed, and rate limits are not equivalent across replica counts. |
| Auth | **Go for further isolated validation.** Login and recovery worked, but CPU saturated at this offered load; ratify latency/capacity and data-path behavior before wider rollout. |
| File | **Go for further isolated validation.** Health traffic, CPU scale-out and zone recovery worked. File reads/writes, AWS dependencies and event delivery were not exercised. |
| Web | **Go for further isolated validation.** Static serving, CPU scale-out and pod recovery worked; the zone drain had two connection refusals. Browser/API journeys and owner SLO sign-off remain open. |
| Document | **No-go for horizontal scaling.** Kept single-replica; no pod or zone disruption applied to it. |

This is a single-host scheduling and eviction rehearsal, not proof of
cloud-AZ loss, production capacity, backend failover, or owner sign-off.

## Rollback

For reversal in an opted-in target, roll back each release to its known-good
Helm revision (`helm rollback <release> <revision> -n <namespace>`) and
check readiness and that the HPA/PDB have been removed before resuming
traffic. Delete the disposable kind cluster after collecting evidence.
