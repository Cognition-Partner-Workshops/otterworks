# Fleet readiness

## Kubernetes 1.35 API compatibility

This check used only a local kind v1.35.0 cluster. API PASS does not mean the workload is ready for the upgrade wave. This sweep did not check drift or capacity.

For every row, the recorded last known-good Git revision is `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2`.

| Workload | Owner (desired) | Last known-good Helm revision | Restart constraint | Kubernetes 1.35 API status |
| --- | --- | --- | --- | --- |
| api-gateway | platform-edge | 1; per the supplied live history, rev 1 was restored as rev 3 in `devops-20261128` | Rolling update must keep one replica ready; no window recorded | **PASS** for the Helm render; **HELD for 1.35** by owner decision |
| auth-service | identity | 1 | None recorded | **PASS** |
| collab-service | collaboration | 1 | None recorded | **PASS**; the deployed copy still lacks owner labels per the supplied record. No convergence while the owner's decision is pending. |
| document-service | content | 1 | Approved maintenance window only; PDB `minAvailable: 2` | **PASS**, including the standalone `policy/v1` PDB |
| file-service | storage | 1 | None recorded | **RED**: the Helm render passes, but the standalone `policy/v1beta1` PDB is not served. Fix pending in [#3421](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3421). |
| search-service | search | 1 | None recorded | **PASS**, including the standalone `autoscaling/v2` HPA; the capacity gate remains **RED** per owner decision. |

CoreDNS and kube-proxy stay at 1.34 this cycle; no shared add-ons were changed. Before moving api-gateway to 1.35, have platform-runtime and platform-edge confirm compatible add-on versions and get an approved maintenance window. Keep any document-service restart out of the wave until content has an approved window. Every workload has a desired owner; leave collab-service's deployed owner-label and CPU differences with collaboration.

[Local kind 1.35 commands and results](k8s-1.35-api-compat-resweep.md)
