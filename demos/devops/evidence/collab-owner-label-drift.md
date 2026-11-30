# EKS drift: collab-service owner labels

Scope: six Deployments in `otterworks-dev` / `devops-20261129`. Desired state: Helm Deployment templates at `origin/demo-devops`, commit `95273d7c5ce14ced2f4d43e5376edf76262292eb`. The comparison used live Kubernetes reads, not fixture snapshots from the repository.

## Live before and after

**Six Deployments compared; five drift fields before, three after.** The two owner label entries were the only configuration changes between the live captures. The comparison ignores server-managed fields and treats rendered `env: null` and an omitted live `env` as equivalent.

| Workload | Field | Git | Live before | Live after | Disposition |
| --- | --- | --- | --- | --- | --- |
| collab-service | Deployment `metadata.labels.owner` | `collaboration` | Absent | `collaboration` | Restored |
| collab-service | Pod template `spec.template.metadata.labels.owner` | `collaboration` | Absent | `collaboration` | Restored |
| collab-service | Container CPU request | `100m` | `320m` | `320m` | Held for Collaboration |
| api-gateway | Readiness probe HTTP path | `/health` | `/healthz` | `/healthz` | Held for Platform Edge |
| api-gateway | Liveness probe HTTP path | `/health` | `/healthz` | `/healthz` | Held for Platform Edge |

## Commands and trimmed output

Recorded sequence (capture paths shortened). The Helm inputs are from the commit above; the kubeconfig points to `otterworks-dev`.

```sh
ns=devops-20261129
for app in api-gateway auth-service collab-service document-service file-service search-service; do
  helm template "$app" platform/standards/helm/app --namespace "$ns" \
    -f demos/devops/values/common.yaml -f "demos/devops/values/$app.yaml" \
    --show-only templates/deployment.yaml
done

export KUBECONFIG="$HOME/drift/otterworks-dev.kubeconfig"
kubectl -n "$ns" --request-timeout=20s get deployments -o yaml > before.yaml
patch='{"metadata":{"labels":{"owner":"collaboration"}},"spec":{"template":{"metadata":{"labels":{"owner":"collaboration"}}}}}'
kubectl -n "$ns" --request-timeout=20s patch deployment collab-service \
  --type=strategic -p "$patch" --dry-run=server -o yaml > dry-run.yaml
kubectl -n "$ns" --request-timeout=20s get deployment collab-service -o yaml > apply-preflight.yaml
kubectl -n "$ns" --request-timeout=20s patch deployment collab-service \
  --type=strategic -p "$patch"
kubectl -n "$ns" --request-timeout=20s get deployments -o yaml > after.yaml
```

```text
Drift count: 5 (owner labels, CPU requests and probe paths across six)
Verified: exactly two owner labels added; all other config unchanged.
Drift count: 3 (owner labels, CPU requests and probe paths across six)
All selectors, non-label collab config and five other deployments unchanged.
```

The dry-run candidate matched the preflight configuration except for the two owner label additions. The immutable Deployment selector (`app: collab-service` and `app.kubernetes.io/instance: collab-service`) remained satisfied. The pod template change triggered a new rollout; it did not establish workload readiness.

## Rollout caveat

All six had zero ready replicas and reported `Progressing=False` / `ProgressDeadlineExceeded` before the patch. All six still had zero ready replicas in the after capture. Five retained `ProgressDeadlineExceeded`; `collab-service` reported `Progressing=True` / `ReplicaSetUpdated` in the immediate after capture. The patch restored labels, not availability.

| Deployment | Before: ready / desired | Before: Progressing reason | After: ready / desired | After: Progressing reason |
| --- | --- | --- | --- | --- |
| api-gateway | 0/1 | ProgressDeadlineExceeded | 0/1 | ProgressDeadlineExceeded |
| auth-service | 0/1 | ProgressDeadlineExceeded | 0/1 | ProgressDeadlineExceeded |
| collab-service | 0/1 | ProgressDeadlineExceeded | 0/1 | ReplicaSetUpdated |
| document-service | 0/2 | ProgressDeadlineExceeded | 0/2 | ProgressDeadlineExceeded |
| file-service | 0/1 | ProgressDeadlineExceeded | 0/1 | ProgressDeadlineExceeded |
| search-service | 0/1 | ProgressDeadlineExceeded | 0/1 | ProgressDeadlineExceeded |

See the [fleet readiness board](fleet-board.md) for the resulting hold state.
