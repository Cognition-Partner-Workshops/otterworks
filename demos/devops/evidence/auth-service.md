# Fleet Readiness Evidence — `auth-service`

| Field | Value |
| --- | --- |
| **Workload** | `auth-service` |
| **Owner** | Identity (`owner: identity`) |
| **Target Kubernetes version** | `1.35.0` |
| **Last known-good** | Helm revision `3` (`deployed`, `platform-app-1.0.0`, `2026-11-30 05:41:25 UTC`); Git base SHA `5d735bb` (`demo-devops`) |
| **Restart constraint** | Stateless web Deployment (`RollingUpdate`, `maxSurge: 25%`, `maxUnavailable: 25%`); tolerates rolling restart |
| **API compatibility (1.35)** | Pass — no removed APIs (`Summary: 4 resources found in 1 file - Valid: 4, Invalid: 0, Errors: 0, Skipped: 0`) |
| **Desired vs observed** | Clean after PR — live hotfix `image.tag: "1.27-alpine"` codified in `demos/devops/values/auth-service.yaml`; Deployment (`1/1` Ready, `0` restarts), Service, NetworkPolicy, ConfigMap, labels, probes, and resources match Git |
| **Held items** | None |
| **Upgrade PR** | [#3481](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3481) |

## Validation (Kubernetes 1.35)

```sh
helm template auth-service platform/standards/helm/app \
  --namespace devops-20261130 \
  -f demos/devops/values/common.yaml \
  -f demos/devops/values/auth-service.yaml \
  --kube-version 1.35.0 > /tmp/auth-service.render.yaml

kubeconform -kubernetes-version 1.35.0 -strict -summary /tmp/auth-service.render.yaml
```

- **Before**: `Summary: 4 resources found in 1 file - Valid: 4, Invalid: 0, Errors: 0, Skipped: 0` (rendered `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine`)
- **After**: `Summary: 4 resources found in 1 file - Valid: 4, Invalid: 0, Errors: 0, Skipped: 0` (rendered `public.ecr.aws/nginx/nginx-unprivileged:1.27-alpine`)

## Read-Only Live Drift Recheck (`otterworks-dev` / `devops-20261130`)

| Field | Git (after PR) | Live (`devops-20261130`) | Status |
| --- | --- | --- | --- |
| `image` | `public.ecr.aws/nginx/nginx-unprivileged:1.27-alpine` | `public.ecr.aws/nginx/nginx-unprivileged:1.27-alpine` | Match (hotfix codified) |
| `replicas` | `1` | `1` (`1/1` Ready, `0` restarts) | Match |
| `labels` (`owner`, `cost-center`, `app`) | `identity`, `platform`, `auth-service` | `identity`, `platform`, `auth-service` | Match |
| `resources.requests` | `100m` CPU / `128Mi` mem | `100m` CPU / `128Mi` mem | Match |
| `resources.limits` | `500m` CPU / `256Mi` mem | `500m` CPU / `256Mi` mem | Match |
| `readinessProbe` / `livenessProbe` | `HTTP GET /health:http` (`1s`/`21s`, period `2s`, threshold `4`) | `HTTP GET /health:http` (`1s`/`21s`, period `2s`, threshold `4`) | Match |
| `Service` | `ClusterIP` port `80 -> http` | `ClusterIP` port `80 -> http` | Match |
| `NetworkPolicy` | `auth-service` (Ingress: `ingress-nginx`, `monitoring`, same-ns) | `auth-service` (Ingress: `ingress-nginx`, `monitoring`, same-ns) | Match |
| `ConfigMap` | `auth-service-config` (`default.conf`) | `auth-service-config` (`default.conf`) | Match |
| `HPA` / `PDB` | None | None | Match |
