# Fleet Readiness Evidence — `file-service`

## Fleet Board Row

| Workload | Owner | Last Known-Good | Restart Constraint | API Compatibility (k8s 1.35) | Desired vs Observed (Live Read-Only) | Held Items | PR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `file-service` | Storage (`owner: storage`) | Helm rev `3` (`platform-app-1.0.0`, `2026-11-30T05:41:58Z`), `demo-devops` base SHA `5d735bb` (`5d735bb76b2379f673da3211ad85ba232dedd972`) | Rolling restart (`maxSurge: 25%`, `maxUnavailable: 25%`); note `PodDisruptionBudget` sets `minAvailable: 1` with `replicas: 1` | PASS (after migrating `pdb.yaml` from `policy/v1beta1` to `policy/v1`: 5 Valid, 0 Invalid, 0 Errors) | No drift on deployed resources (`Deployment` 1/1 Ready, `Service`, `NetworkPolicy`, `ConfigMap`); `PodDisruptionBudget` not yet present live (pending PR deploy) | none | [#3485](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3485) |

## API Compatibility Validation (Kubernetes 1.35.0)

Commands run from repo root:
```sh
helm template file-service platform/standards/helm/app \
  --namespace devops-20261130 \
  -f demos/devops/values/common.yaml \
  -f demos/devops/values/file-service.yaml \
  --kube-version 1.35.0 > /tmp/file-service.render.yaml
kubeconform -kubernetes-version 1.35.0 -strict -summary \
  /tmp/file-service.render.yaml demos/devops/manifests/file-service
```

- **Before (`policy/v1beta1`):**
  ```text
  demos/devops/manifests/file-service/pdb.yaml - PodDisruptionBudget file-service failed validation: could not find schema for PodDisruptionBudget
  Summary: 5 resources found in 2 files - Valid: 4, Invalid: 0, Errors: 1, Skipped: 0
  ```
- **After (`policy/v1`):**
  ```text
  Summary: 5 resources found in 2 files - Valid: 5, Invalid: 0, Errors: 0, Skipped: 0
  ```

## Read-Only Live Drift Recheck (`otterworks-dev`, `us-east-1`, `devops-20261130`)

| Field | Git (Desired) | Live (Observed) | Status |
| --- | --- | --- | --- |
| Helm release / chart | `file-service` (`platform-app-1.0.0`) | rev `3`, `deployed` (`platform-app-1.0.0`) | Match |
| Deployment readiness | `replicas: 1` | `1/1` Ready, `0` restarts, `Available=True` | Match |
| Container image | `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine` | `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine` | Match |
| Resources (req / lim) | `100m/128Mi` / `500m/256Mi` | `100m/128Mi` / `500m/256Mi` | Match |
| Probes (readiness / liveness) | `GET /health:http` (`initialDelay: 1s/21s`, `period: 2s`, `failureThreshold: 4`) | `GET /health:http` (`initialDelay: 1s/21s`, `period: 2s`, `failureThreshold: 4`) | Match |
| Env vars | none | none | Match |
| Labels (`app`, `owner`, `cost-center`, `app.kubernetes.io/*`) | `app=file-service`, `owner=storage`, `cost-center=platform` | Identical on Deployment, Pod template, Service, NetworkPolicy, ConfigMap | Match |
| Service | `ClusterIP` port `80 -> http` | `ClusterIP` port `80 -> http` | Match |
| NetworkPolicy | `Ingress` from `ingress-nginx`, `monitoring`, same-namespace pods | Identical | Match |
| ConfigMap (`file-service-config`) | `default.conf` listening on `8080` returning `200 "ok\n"` | Identical | Match |
| HPA | none | none | Match |
| PodDisruptionBudget | `policy/v1` (`minAvailable: 1`, `matchLabels: {app: file-service}`) | Not present live (blocked previously by removed `policy/v1beta1`) | Pending deploy |

## Held Decisions

None.

## Rollback

Revert this PR. No live cluster changes were applied.
