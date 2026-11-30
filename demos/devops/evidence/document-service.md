# Fleet readiness: document-service

| Workload | Owner | Deployed revision | Desired revision | API status | Add-on status | HPA | Requests | Proof | Rollback | Readiness |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| document-service | Content | Last known-good Helm revision 3 (`deployed`; 1/1 replicas Ready) | `demo-devops` base `5d735bb76b2379f673da3211ad85ba232dedd972` plus this PR | Kubernetes 1.35: 5 valid, 0 invalid, 0 errors after migrating to `autoscaling/v2` | Not assessed in this workload check | Minimum held for Content; maximum 6, CPU 75% and memory 80% match | CPU 100m, memory 128Mi match | [Validation](#kubernetes-135-validation) · [Read-only drift](#read-only-drift-recheck) · [PR #3486](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3486) | Revert the PR; nothing was applied live | held |

## Kubernetes 1.35 validation

`helm template` exited 0 before and after, writing the rendered manifests to file with no stderr. The chart render and the raw HPA were checked with `kubeconform -kubernetes-version 1.35.0 -strict -summary`.

Before: `autoscaling/v2beta2` was removed in Kubernetes 1.26.

```text
demos/devops/manifests/document-service/hpa.yaml - HorizontalPodAutoscaler document-service failed validation: could not find schema for HorizontalPodAutoscaler
Summary: 5 resources found in 2 files - Valid: 4, Invalid: 0, Errors: 1, Skipped: 0
```

After: `autoscaling/v2` keeps the same target, replica bounds, and utilization metrics. Scale-up uses a 60-second stabilization window and adds at most two pods per 60 seconds. Scale-down retains the 300-second stabilization window and default policies.

```text
Summary: 5 resources found in 2 files - Valid: 5, Invalid: 0, Errors: 0, Skipped: 0
```

## Read-only drift recheck

Compared the proposed render and raw HPA to the live resources. Only two declared fields differed after the Git changes; both are held for Content. No changes were made live.

| Field | Git | Live | Status |
| --- | --- | --- | --- |
| Deployment replicas | 2 | 1 (1 Ready) | Held for Content; unchanged |
| HPA `minReplicas` | 2 | 1 | Held for Content; unchanged |
| HPA API | `autoscaling/v2` | `autoscaling/v2` | Matches after API migration |
| HPA maximum and resource utilization targets | 6; CPU 75%, memory 80% | Same | Matches |
| Deployment `DOC_MAX_UPLOAD_MB` | `"64"` | `"64"` | Live hotfix codified; absent from base Git |
| Deployment image | `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine` | Same | Matches |
| Declared labels | `owner=content`, `cost-center=platform`, app and chart labels where declared | Same | Matches |
| NetworkPolicy | Ingress from the same namespace, `ingress-nginx`, and `monitoring` for the selected workload pods | Same | Matches |
| Deployment readiness and liveness probes | `/health` on named port `http`; delays 1s / 21s, period 2s, failure threshold 4 | Same | Matches |
| Deployment resources | Requests CPU 100m and memory 128Mi; limits CPU 500m and memory 256Mi | Same | Matches |
