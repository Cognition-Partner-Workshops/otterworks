# Multi-service FinOps attribution fixtures

These fixtures cover 12 tagged dev services grouped under 4 cost anomaly IDs across matched 7-day windows (`2026-11-14..2026-11-20` baseline and `2026-11-21..2026-11-27` observed).

- `anomalies.json`: the 4 anomaly groups and service totals.
- `billing.csv`: per-service baseline and observed usage plus one untagged `DataTransfer-Regional-Bytes` residual row per anomaly.
- `cloudtrail.json`: synthetic CloudTrail events keyed by `resource_id` for configuration changes.

