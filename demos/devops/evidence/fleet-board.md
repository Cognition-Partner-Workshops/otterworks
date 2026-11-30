# Fleet readiness

Drift check for the six Deployments on `otterworks-dev` / `devops-20261129`. Desired Helm render: `origin/demo-devops@95273d7`. Deployed revisions below are Kubernetes Deployment revisions, not Helm revisions. A last healthy Helm revision, approved restart window, HPA behavior, capacity, and API/add-on compatibility were not verified by this check.

| Workload | Owner | Deployed revision | Desired revision | Live requests (CPU / memory) | Drift after | Readiness |
| --- | --- | --- | --- | --- | --- | --- |
| api-gateway | Platform Edge | 1 | `95273d7` | `100m / 128Mi` | Readiness and liveness: `/healthz` vs Git `/health` | Held: 0/1 ready, ProgressDeadlineExceeded |
| auth-service | Identity | 1 | `95273d7` | `100m / 128Mi` | None | Held: 0/1 ready, ProgressDeadlineExceeded |
| collab-service | Collaboration | 3 (before: 2) | `95273d7` | `320m / 128Mi` | Both owner labels restored; CPU request still `320m` vs Git `100m` | Held: 0/1 ready, ReplicaSetUpdated |
| document-service | Content | 1 | `95273d7` | `100m / 128Mi` | None | Held: 0/2 ready, ProgressDeadlineExceeded |
| file-service | Storage | 1 | `95273d7` | `100m / 128Mi` | None | Held: 0/1 ready, ProgressDeadlineExceeded |
| search-service | Search | 1 | `95273d7` | `20m / 64Mi` | None | Held: 0/1 ready, ProgressDeadlineExceeded |

Ready: 0; held: 6; rejected: 0. See [live before/after and patch evidence](collab-owner-label-drift.md).
