# ClickHouse document-list On-Call alert

Deploy only in `otterworks-clickhouse`, after the observability baseline, document-service OTel server spans, and hosted observability access are live. The chart reads only `CLICKHOUSE_RO_USER` and `CLICKHOUSE_RO_PASSWORD` from the existing tenant `observability-access` Secret. Create a separate tenant Secret named `observability-oncall` with `DEVIN_WEBHOOK_URL` and `DEVIN_WEBHOOK_SECRET` from the existing EXT - Core - OtterWorks “OtterWorks document latency” responder. Do not put these values in Helm values, Git, or shell history.

```sh
helm upgrade --install observability-oncall infrastructure/helm/observability-oncall \
  -n otterworks-clickhouse --set enabled=true
```

The evaluator posts read-only SQL to hosted ClickHouse once a minute. It pages once per breach, and at most once every 30 minutes per process, when document-service server spans for the exact document-list route exceed 1s p95 with at least 10 requests in two minutes. This is a demo alert, not Prometheus histogram or hold-time parity. The tenant ClickHouse has a dedicated collector; allow untagged app spans, but reject spans explicitly tagged to a different namespace. The relay sends an Alertmanager-shaped firing payload with a top-level `message` and independent SQL instructions for the responder using the existing EXT org secrets. Neither shared Alertmanager nor ClickStack configuration is changed.

For a single, clearly labeled historical test page with no replay or faults, first identify a two-minute window with a real breach, then run (replace the timestamp with that window's end):

```sh
helm upgrade --install observability-oncall-test infrastructure/helm/observability-oncall \
  -n otterworks-clickhouse --set-string testWindowEnd=2026-12-10T22:20:00Z
kubectl -n otterworks-clickhouse logs job/observability-oncall-test-test
```

Open [EXT On-Call Alerts & Bugs](https://partner-workshops.devinenterprise.com/org/ext-core-otterworks/oncall?tab=alerts), confirm the test event is Investigated, and check its investigation report for the independent SQL result. Disable live evaluation without deleting resources by scaling the Deployment to zero. The evaluator suppresses repeats and enforces the 30-minute minimum while running, but both reset on restart, so restarting it during a breach can send the same alert again.
