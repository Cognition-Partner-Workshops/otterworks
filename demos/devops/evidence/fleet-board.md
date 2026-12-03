# Fleet board — OtterWorks dev EKS

2026-11-30 observer read. This is the live app fleet, not the kind upgrade fixture;
see [read-only drift evidence](eks-workload-drift.md) for commands and scope.

| Scope | Drift disposition |
|---|---|
| Golden tenant `main` | Checked: app digests match ECR `main`; app requests, limits and replicas match Git. The planted admin readiness fault is not changed. |
| On-call tenant | **Held** for document memory, report liveness and collab image. Default renders remain byte-identical; selecting on-call as a render-only candidate makes its explicit zero-replica admin overlay win. No canary or sync was run. |
| Suspended demos | **Held** at zero. Four variants have older golden collab digests; refresh during an approved Git sync. ODL custom workloads and the retail branch profile were not re-created. |
| Upgrade readiness | Not assessed: target-minor APIs, last-healthy Helm revisions, restart windows and before/after capacity are unverified. |
