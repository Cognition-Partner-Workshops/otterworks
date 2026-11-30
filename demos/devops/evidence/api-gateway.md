# api-gateway — Kubernetes 1.35 readiness

| Workload | Owner | Last known-good | API compatibility | Desired vs observed | Restart constraint | Capacity envelope | Held for owner | Upgrade PR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| api-gateway | Platform Edge | Helm revision 3 (deployed, 1/1 Ready); `demo-devops` base `5d735bb76b2379f673da3211ad85ba232dedd972` | Pass: 5 valid, 0 invalid, 0 errors, 0 skipped | Helm-managed fields checked match Git; standalone Ingress not present live | Restart tolerance and maintenance window not validated; no restart performed | Not validated; no bounded load run | Platform Edge: decide whether to deploy the standalone Ingress; confirm restart window and capacity envelope before a wave | [#3482](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3482) |

## API compatibility

The standalone Ingress used `networking.k8s.io/v1beta1`, removed in Kubernetes 1.22. It now uses `networking.k8s.io/v1`, with class `nginx`, path `/` of type `Prefix`, and backend `api-gateway:80`. The host and proxy body size annotation are unchanged. The Helm render was byte-for-byte identical before and after.

```sh
helm template api-gateway platform/standards/helm/app --namespace devops-20261130 -f demos/devops/values/common.yaml -f demos/devops/values/api-gateway.yaml --kube-version 1.35.0 > /tmp/api-gateway.render.yaml
kubeconform -kubernetes-version 1.35.0 -strict -summary /tmp/api-gateway.render.yaml demos/devops/manifests/api-gateway
```

Before (Helm exit 0, no stderr; kubeconform exit 1):

```text
demos/devops/manifests/api-gateway/ingress.yaml - Ingress api-gateway failed validation: could not find schema for Ingress
Summary: 5 resources found in 2 files - Valid: 4, Invalid: 0, Errors: 1, Skipped: 0
```

After (Helm exit 0, no stderr; kubeconform exit 0):

```text
Summary: 5 resources found in 2 files - Valid: 5, Invalid: 0, Errors: 0, Skipped: 0
```

## Live drift recheck — 2026-11-30, read-only

`helm list` and `helm history` showed revision 3 deployed. The release manifest matched the Git Helm render and did not include the standalone Ingress. The live cluster advertises `networking.k8s.io/v1` for Ingress.

| Field | Git | Live | Status |
| --- | --- | --- | --- |
| Image | `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine` | Same | Match (image reference) |
| Replicas | 1 | 1 desired, 1 Ready and available | Match |
| Readiness probe path | `/health` | `/health` (Deployment and running Pod) | Match after earlier rollback |
| Liveness probe path | `/health` | `/health` (Deployment and running Pod) | Match after earlier rollback |
| CPU requests / limits | `100m` / `500m` | `100m` / `500m` | Match |
| Memory requests / limits | `128Mi` / `256Mi` | `128Mi` / `256Mi` | Match |
| Ownership and workload labels | `owner=platform-edge`, `cost-center=platform`, `app=api-gateway`, Helm labels | Same on Deployment, Pod template, Service, ConfigMap and NetworkPolicy | Match |
| Service | `ClusterIP`, port 80 | `ClusterIP`, port 80 | Match |
| ConfigMap | `api-gateway-config` | Same data | Match |
| NetworkPolicy | `api-gateway`, allows same-namespace Pods and configured ingress/monitoring namespaces | Same policy spec | Match |
| HPA | None | No HPA targeting `api-gateway` | Match |
| Standalone Ingress | `networking.k8s.io/v1` after this PR; not in Helm | No `api-gateway` Ingress object | Held for Platform Edge; deployment would change routing |

No hotfix needed codification. No changes to replicas, HPA, CPU requests or probes were made in Git or live. The observed values fixture was left unchanged.

Rollback: revert the PR. Nothing was applied live.
