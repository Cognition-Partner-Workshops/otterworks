# collab-service upgrade readiness

Read-only EKS recheck on 2026-11-30 UTC. No live changes were made.

| Workload | Owner | Deployed revision (last known-good) | Desired revision (Git base) | API status | Add-on status | HPA | Requests | Proof | Rollback | Readiness |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| collab-service | Collaboration | Helm revision 3, Deployed; 1/1 Ready | `5d735bb76b2379f673da3211ad85ba232dedd972` on `demo-devops` | Kubernetes 1.35 strict validation passed: app 4/4, telemetry 1/1 | Not in scope | None in Git or live | CPU: 100m Git, 320m live (held for Collaboration); memory: 128Mi matches | [Read-only comparison](#desired-vs-observed); [PR #3484](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3484) | Revert the PR; no live rollback needed | Held |

- **Restart constraint:** No workload-specific restart tolerance or maintenance window was verified. Collaboration must confirm before any rollout.
- **Capacity envelope:** Not verified; no before/after load was run in this read-only recheck.
- **Telemetry chart:** Version `0.4.4` declares Kubernetes `>=1.30.0-0 <1.36.0-0` and uses `metrics.port` (unchanged port `9090`).

## Desired vs observed

Git refers to the shared app chart rendered with the common and collab-service values. Helm history lists revision 3 as `deployed`; its stored manifest also requests 100m CPU. The live Deployment was 1/1 Ready with the current generation observed.

| Field | Git | Live | Status |
| --- | --- | --- | --- |
| Image | `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine` | Same | Match |
| Replicas | 1 | 1 configured, 1 Ready | Match |
| CPU request | 100m | 320m | Held for Collaboration; neither side changed |
| Memory request | 128Mi | 128Mi | Match |
| CPU / memory limits | 500m / 256Mi | 500m / 256Mi | Match |
| HPA | None | None targeting collab-service | Match |
| Probes | Readiness and liveness HTTP `/health` on `http`; no startup probe | Same, with API defaults | Match |
| Environment | No `env` entries or `envFrom` | None | Match |
| Deployment / pod-template labels | `owner=collaboration`, `cost-center=platform`, and app / Helm labels | Same | Match |
| NetworkPolicy | `collab-service`; ingress from `ingress-nginx`, `monitoring`, and same-namespace pods | Present with identical labels, selectors, and rules | Match |
