# Platform on-call baseline

Use a full deployment in the registered `otterworks-oncall` tenant.
`scripts/deploy-tenant.sh` loads the overlays under
`infrastructure/helm/tenant-values/oncall/` for the on-call tenant only.
The driver requires an explicit kube context, a registered tenant, and the
overlay marker on the chosen service. The default charts do not arm any fault.
For the collaboration load driver, install the existing Node dependencies
with `npm ci --prefix services/collab-service`. For both load drivers, export
`ONCALL_ACCESS_TOKEN` for a disposable user in the on-call tenant.

## Install paging

Apply `prometheus.yaml` in the on-call tenant after the baseline settles.
`alertmanager.yaml` is a standalone config for local validation. For a shared
Alertmanager, prepend its one child route to the existing routes and append
only the `platform-oncall-devin` receiver. Keep the existing root receiver and
other routes intact. Mount an operator-managed Secret named
`platform-oncall-webhook` with keys `url` and `secret` in Alertmanager's
namespace. The receiver reads these directly and sends the secret as
`X-Webhook-Secret`. The destination must be the Bot's webhook automation in
the DevOps persona's org. Before arming, check that the rule is loaded and the
tenant labels select the intended receiver. Remove just this route, receiver,
and mount at teardown.

## Arm and disarm

Run each pair against one service at a time. Pass the same context to both
commands. The load commands stay in the foreground and use a loopback
port-forward for at most 175 seconds. An OOM can break the port-forward.
Check `lastState.terminated.reason=OOMKilled` to identify the cause.

| Pattern | Services | Arm does | Disarm does |
|---|---|---|---|
| `oom` | `document-service`, `collab-service` | Exports distinct documents or edits and reconnects to rooms through a loopback port-forward | Stops load and restarts the target to clear memory. With the fixture token, also soft-deletes that user's export fixtures. |
| `config` | `file-service`, `auth-service` | Removes one key from the deployed ConfigMap and rolls a pod without it | Restores the key from Helm and rolls a healthy pod |
| `startup` | `analytics-service`, `report-service` | Rolls a pod with an 85-second pre-serve warm-up | Clears the warm-up env override and rolls a healthy pod |

```sh
python3 incident/oncall/fault.py --context "$ONCALL_CONTEXT" arm oom document-service
python3 incident/oncall/fault.py --context "$ONCALL_CONTEXT" disarm oom document-service
```

Record the alert timestamp, deployment revision, last container termination
reason, kubelet events, and the time health is restored. The restart and
availability rules do not distinguish failed liveness probes from an app
crash; use the pod events for that distinction. Capture the same signals
under the same load after the fix.

## Prior incidents

`history/alerts.jsonl` is a seeded November 2026 export. Its 48 rows are
notifications, not 48 distinct incidents. Use `incident_id` to join the
postmortems and calculate recovery time once per incident. Import
`history/bot-memory.md` as prior on-call context. Keep this export out of
live before-and-after measurements.

## Check default chart renders

Run `bash incident/oncall/check_default_render.sh origin/main` from the
baseline branch before merging. The check compares each app chart with the
same release settings and no tenant overlays.
