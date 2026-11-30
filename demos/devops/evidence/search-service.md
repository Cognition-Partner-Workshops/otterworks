# Search service upgrade readiness

| Workload | Owner | Deployed revision | Desired revision | API status | Add-on status | HPA | Requests | Proof | Rollback | Readiness |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| search-service | Search | Helm revision 3 (deployed; 1/1 Ready) | `demo-devops` base `5d735bb76b2379f673da3211ad85ba232dedd972` plus this change | Kubernetes 1.35 strict validation: 6 valid, 0 invalid, 0 errors | Not assessed in this workload recheck | Not configured in Git or live | 20m CPU, 64Mi memory in Git and live | [Read-only drift recheck](#read-only-drift-recheck) | Revert the PR; nothing applied live | Held |

The Helm revision and base SHA are separate references: `helm history` identifies the deployed revision, and Git identifies the comparison baseline.

PR: [#3483](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3483).

## Read-only drift recheck

The four Git-rendered objects matched Helm revision 3's stored manifest. The Deployment's observed generation was current, with one Ready and available replica. No image or environment hotfix was found.

| Field | Git | Live | Status |
| --- | --- | --- | --- |
| Deployment image | `public.ecr.aws/nginx/nginx-unprivileged:stable-alpine` | Same | Match |
| Replicas | 1 | 1 desired, 1 Ready | Match |
| CPU / memory requests | 20m / 64Mi | 20m / 64Mi | Match |
| CPU / memory limits | 25m / 128Mi | 25m / 128Mi | Match |
| Probes | Readiness and liveness `/health` on `http`; no startup probe | Same declared settings, plus Kubernetes defaults | Match |
| Container environment | No `env` entries or `envFrom` | No entries or sources | Match |
| Labels | `app=search-service`, `owner=search`, `cost-center=platform`, Helm labels | Same on Deployment, pod template, Service, ConfigMap and NetworkPolicy | Match |
| Service and ConfigMap | ClusterIP Service; `search-service-config` | Same declared Service settings and ConfigMap data | Match |
| HPA | Not declared | None targets search-service | Match |
| NetworkPolicy | `search-service` ingress allows ingress-nginx, monitoring and same-namespace pods | Same selectors and ingress rules | Match |
| CronJob | `search-service-reindex`, `batch/v1`, daily at 03:00 | NotFound | Missing; held for Search |
| FlowSchema | `search-service-priority`, `flowcontrol.apiserver.k8s.io/v1`, cluster-scoped | Read forbidden | Presence unverified; held for Search to coordinate verification |

Search owns the decision whether to deploy the missing CronJob and to follow up on privileged verification of the FlowSchema. No replica, HPA, resource or probe changes were indicated or made. Rolling restart tolerance, an approved restart window and the workload's capacity envelope were not verified in this read-only scope; Search owns those checks before a rollout. No resources were applied live.
