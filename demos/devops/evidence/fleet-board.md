# Fleet readiness board

## Desired versus observed drift (criterion 5)

**RED / HELD:** one live EKS Deployment and five fresh local kind Deployments checked. `collab-service` has configuration drift and is held for the owner's decision. A match here covers only CPU/memory requests and limits, Deployment spec replicas, image, and owner labels; it is not upgrade or capacity clearance.

| Workload | Desired owner | Last known-good Git SHA / Helm revision | Restart constraint | Source | Drift / disposition |
| --- | --- | --- | --- | --- | --- |
| api-gateway | platform-edge | `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2` / 1 | Rolling update keeping at least one replica ready | Live `otterworks-dev`, `devops-20261128` | Match; rev 1 restored as rev 3, 1/1 ready. Held for 1.35. |
| auth-service | identity | `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2` / 1 | No restart constraint | Local kind | Match. |
| collab-service | collaboration (observed owner labels missing) | `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2` / 1 | Not recorded; confirm before any rollout | Local kind | RED / HELD: CPU request `100m` desired, `320m` observed; both owner labels missing. No convergence. |
| document-service | content | `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2` / 1 | Approved maintenance window only; PDB `minAvailable: 2` | Local kind | Match; no change. |
| file-service | storage | `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2` / 1 | Not recorded | Local kind | Match; separate `policy/v1` PDB fix is in [#3421](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3421). |
| search-service | search | `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2` / 1 | Not recorded | Local kind | Match; capacity stays RED this cycle by owner decision. |

CoreDNS and kube-proxy stay at 1.34 this cycle. No shared add-on changes.

[Capture, drift output, and Windows replay](fleet-drift.md). Windows exited `1` with the same six Deployments and three `collab-service` differences as Linux; [Windows JSON](fleet-drift-windows.json) matches the Linux result after parsing. The disposable kind cluster was deleted; `kind get clusters` reported `No kind clusters found`.
