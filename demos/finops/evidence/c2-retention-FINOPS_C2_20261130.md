# Dev log retention trial — FINOPS_C2_20261130

On November 30, 2026 UTC, the trial changed one CloudWatch Logs retention policy on the throwaway `workshop-finops` tenant in `otterworks-dev` (`us-east-1`). The document-service load and the CloudTrail single-change checks passed. The changed group had no log streams, so this trial **did not demonstrate savings on active logs**. Billed savings: **$0.00**; no billing-window savings were measured.

## Retention and workload

The core-profile tenant was deployed with a 72-hour TTL; its seven workload pods were ready. The trial groups were created and tagged during setup before the Before run. The two groups and all nine existing tenant shipper groups carried `run_token=FINOPS_C2_20261130` and `Expires=2026-12-03T00:30:00Z`.

| CloudWatch group | Before | After |
| --- | ---: | ---: |
| `/otterworks/workshop-finops/document-service` | 14 days | 7 days |
| `/otterworks/workshop-finops/audit-service` | 90 days | 90 days |
| Nine groups under `/otterworks/eks/otterworks-dev/otterworks-workshop-finops/` | 7 days each | 7 days each |

Only tags were added to the shipper groups; no shipper retention policy was changed. The separate document-service shipper group had a log stream; the trial group above had none. There was no audit retention write during the trial window.

Each phase sent the same 100 sequential `GET /api/v1/documents` list requests at a target of 10 requests/sec, with identical pagination and a fixed synthetic owner. HTTP 200 with valid document-list JSON counted as success. Both phases used the same service port-forward: ingress returned HTTP 401 without credentials, and the HTTPS hostname did not pass certificate verification. The latency figures are end-to-end through the port-forward, not through the ingress. Percentiles use nearest rank over successful requests.

| Phase | Start (UTC) | End (UTC) | Successes | p50 (ms) | p95 (ms) |
| --- | --- | --- | ---: | ---: | ---: |
| Before | `2026-11-30T00:46:46.819284Z` | `2026-11-30T00:46:56.793775Z` | 100/100 | 74.760814 | 80.759379 |
| After | `2026-11-30T00:47:04.616867Z` | `2026-11-30T00:47:14.593685Z` | 100/100 | 74.955038 | 80.950533 |

**Pass:** Both phases were 100/100 and After p95 was 0.24% higher, within the 10% gate. CloudWatch returned all six datapoints: `Successes`, `P50Latency`, and `P95Latency` in `OtterWorks/FinOpsC2` with dimensions `Tenant=workshop-finops`, `RunToken=FINOPS_C2_20261130`, and `Phase=Before` or `Phase=After`.

## CloudTrail

Between Before end (`2026-11-30T00:46:56.793775Z`) and After start (`2026-11-30T00:47:04.616867Z`), the regional `PutRetentionPolicy` lookup returned exactly one event: `daffe639-72c7-46d3-b076-5e952686c044` at `2026-11-30T00:47:01Z`, setting `/otterworks/workshop-finops/document-service` to 7 days.

The following were **setup events** on November 30 UTC, all before the Before phase started. The group names for the two create and retention operations are under `/otterworks/workshop-finops/`. The nine tag operations are on groups under `/otterworks/eks/otterworks-dev/otterworks-workshop-finops/`.

| UTC | Operation | Group suffix | Event ID |
| --- | --- | --- | --- |
| 00:46:03 | CreateLogGroup (with tags) | document-service | `bf935c8c-e710-47bd-b98a-0986160b3d06` |
| 00:46:04 | PutRetentionPolicy (14 days) | document-service | `8639bdeb-7175-408c-a7d5-38af7a74e476` |
| 00:46:05 | CreateLogGroup (with tags) | audit-service | `8be6cad1-ae12-4ef7-86f1-bba60bf11740` |
| 00:46:06 | PutRetentionPolicy (90 days) | audit-service | `c7fd5740-71f3-4976-ba37-b652d0b06d98` |
| 00:46:32 | TagResource | api-gateway | `2bcf4d7a-a336-4eae-b386-e22680c260f1` |
| 00:46:32 | TagResource | auth-service | `685482e9-7623-46b5-8e4e-8a44b854c91a` |
| 00:46:33 | TagResource | document-service | `86c067f7-4628-44c2-9b97-e8aaedaac25a` |
| 00:46:34 | TagResource | file-service | `dca0b991-fdd8-47f2-afdc-e0148797711d` |
| 00:46:35 | TagResource | ingress-nginx | `c871e4f3-f55c-4d99-9352-8d7a887d8862` |
| 00:46:36 | TagResource | meilisearch | `3e43721e-c755-43ff-9f03-dae5a1607616` |
| 00:46:37 | TagResource | psql | `ff95f6fe-22d2-45d9-84d8-d6a080b73e1a` |
| 00:46:38 | TagResource | redis | `eb832cd3-0ef7-4510-b860-305aaf60a7c9` |
| 00:46:39 | TagResource | web-app | `96a5cb86-9909-4a41-bde2-cb7b68a74f56` |

## Post-trial namespace deletion

EKS control-plane audit logs in `/aws/eks/otterworks-dev/cluster` recorded one successful namespace `delete` (HTTP 200) at `2026-11-30T00:47:44.734Z`. The actor was `system:serviceaccount:otterworks-platform:demo-ops-dashboard` via `kubectl`. Audit ID: `a0ccebfe-1746-4895-a291-be3110aa5356`; Logs Insights query ID: `5c253d21-9d42-4b6e-92b9-2d5d32abe047`.

The `otterworks-platform/demo-platform-reaper-29933325` job ran under that service account with `sweep_orphans=true`. At `2026-11-30T00:47:44.178622697Z` its log said `orphan namespace otterworks-workshop-finops (no TENANT# item) -> GC`, then logged deletion of that namespace. The directly deployed namespace did not go through the dashboard registration path. The baseline TTL reaper explicitly logged that it was keeping the namespace, idle-suspend only scales deployments to zero, and the `cd-tenant` sync path does not delete namespaces. No redeploy was attempted. The 7-day and 90-day CloudWatch policies were still present after the namespace was gone.

## Rollback

Restore only the document-service trial group's baseline, in `us-east-1`:

```sh
aws logs put-retention-policy --log-group-name /otterworks/workshop-finops/document-service --retention-in-days 14
```

No rollback was run during this trial.
