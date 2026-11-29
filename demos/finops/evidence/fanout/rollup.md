# Dev FinOps attribution rollup

Run: `FINOPS_20261128`. Matched seven-day windows: **2026-11-14..2026-11-20** (baseline) and **2026-11-21..2026-11-27** (observed). All amounts are USD for the observed week; claimable means eligible under the fixture gates, not realized savings.

## Anomaly summary

| Anomaly | Baseline | Observed | Variance | Config | Demand | Unexplained | Claimable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `a101-7f4c-4c8b-9001-finops-logs` | 0.3410 | 0.7724 | 0.4314 | 0.1932 | 0.0682 | 0.1700 | 0.1932 |
| `a202-8e5d-4d9c-9002-finops-storage` | 1.3525 | 2.9210 | 1.5685 | 1.1580 | 0.2705 | 0.1400 | 0.6120 |
| `a303-9f6e-4eaf-9003-finops-compute` | 7.2840 | 11.1356 | 3.8516 | 2.2848 | 1.4568 | 0.1100 | 2.2848 |
| `a404-0a7f-4fb0-9004-finops-search` | 0.2450 | 0.6180 | 0.3730 | 0.2340 | 0.0490 | 0.0900 | 0.2340 |
| **Grand total** | 9.2225 | 15.4470 | 6.2245 | 3.8700 | 1.8445 | 0.5100 | 3.3240 |

Demand is baseline cost × (observed requests / baseline requests − 1). Configuration is the remaining variance only on tagged rows joined to the synthetic CloudTrail snapshot by `resource_id`. The untagged charges are entirely unexplained. Every line, anomaly, and grand total reconciles to four decimal places.

## Gate outcomes and follow-up

- **Eligible for retention review — $0.4272:** document, notification, search, and analytics log groups. Commit `a84f1b648` (#3405) sets the dev floor to 14 days from a 7-day variable default; the monitoring module lists all four services. Review the dev retention floor without changing audit retention.
- **Fixture-eligible, repo action unverified — $2.8968:** file ($0.1920), media ($0.4200), and collab ($2.2848). The referenced source files exist, but the storage module manages `otterworks-files-dev` with a 365-day noncurrent expiry, not a disabled 14-day expiry on `otterworks-dev-uploads`; it defines no media scratch EBS volume. The cache module defines optional shared `otterworks-redis-dev`, defaulting to one node, not the fixture's collab-specific 1→2 change. Verify resource ownership and current settings before proposing any repo change; fixture attribution alone is not live proof.
- **Withheld — $0.5460 attributed, $0.0000 claimed:** shared-fleet `EC2NodeClass/default` gp3 30→50 GiB is corroborated by `a84f1b648`, but no shared-fleet change is proposed.
- **Audit — $0.0000 claimed:** `/otterworks/dev/audit-service` stays untouched at 90 days; its entire $0.0360 variance is demand.
- **Untagged — $0.5100 residual, $0.0000 claimed:** all four `DataTransfer-Regional-Bytes` rows lack service and resource tags.
- **Demand only — $0.0000 claimed:** auth, billing, and admin have no joined configuration event.

## Worker cross-check

The visible worker table amounts match recomputation and all anomaly totals match `anomalies.json`. The search/analytics worker's narrative misstated the multiplier: the 7→14 day change doubles demand-adjusted cost, so the configuration increment equals (not doubles) the demand-adjusted cost.

## Per-service worksheet

### logging-and-retention

Worker session: `f2e98365470b485aaef6ea3975d15474`.

| Service | Baseline | Observed | Variance | Config | Demand | Unexplained | Claimable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| document-service | 0.0910 | 0.2184 | 0.1274 | 0.1092 | 0.0182 | 0.0000 | 0.1092 |
| audit-service | 0.1800 | 0.2160 | 0.0360 | 0.0000 | 0.0360 | 0.0000 | 0.0000 |
| notification-service | 0.0700 | 0.1680 | 0.0980 | 0.0840 | 0.0140 | 0.0000 | 0.0840 |
| Untagged `DataTransfer-Regional-Bytes` | 0.0000 | 0.1700 | 0.1700 | 0.0000 | 0.0000 | 0.1700 | 0.0000 |

- `/otterworks/dev/document-service`: PutRetentionPolicy 7d->14d ([`infrastructure/terraform/main.tf`](../../../../infrastructure/terraform/main.tf)).
- `/otterworks/dev/notification-service`: PutRetentionPolicy 7d->14d ([`infrastructure/terraform/main.tf`](../../../../infrastructure/terraform/main.tf)).

### block-and-object-storage

Worker session: `30773a6157b24642b4b2f4c55e212af5`.

| Service | Baseline | Observed | Variance | Config | Demand | Unexplained | Claimable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| tenant-compute | 0.6825 | 1.3650 | 0.6825 | 0.5460 | 0.1365 | 0.0000 | 0.0000 |
| file-service | 0.3200 | 0.5760 | 0.2560 | 0.1920 | 0.0640 | 0.0000 | 0.1920 |
| media-worker | 0.3500 | 0.8400 | 0.4900 | 0.4200 | 0.0700 | 0.0000 | 0.4200 |
| Untagged `DataTransfer-Regional-Bytes` | 0.0000 | 0.1400 | 0.1400 | 0.0000 | 0.0000 | 0.1400 | 0.0000 |

- `ec2nodeclass/default:/dev/xvda`: RunInstances gp3 30->50 GiB (shared fleet) ([`demo-platform/k8s/karpenter/nodepool.yaml`](../../../../demo-platform/k8s/karpenter/nodepool.yaml)).
- `s3://otterworks-dev-uploads`: PutBucketLifecycleConfiguration disabled 14d expiry ([`infrastructure/terraform/modules/storage/main.tf`](../../../../infrastructure/terraform/modules/storage/main.tf)).
- `vol/dev-media-scratch`: ModifyVolume 20->40 GiB ([`infrastructure/terraform/modules/storage/main.tf`](../../../../infrastructure/terraform/modules/storage/main.tf)).

### compute-and-cache

Worker session: `9a2135649c15474e890584db54d6164a`.

| Service | Baseline | Observed | Variance | Config | Demand | Unexplained | Claimable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| auth-service | 0.0600 | 0.0720 | 0.0120 | 0.0000 | 0.0120 | 0.0000 | 0.0000 |
| collab-service | 2.8560 | 5.7120 | 2.8560 | 2.2848 | 0.5712 | 0.0000 | 2.2848 |
| billing-service | 4.3680 | 5.2416 | 0.8736 | 0.0000 | 0.8736 | 0.0000 | 0.0000 |
| Untagged `DataTransfer-Regional-Bytes` | 0.0000 | 0.1100 | 0.1100 | 0.0000 | 0.0000 | 0.1100 | 0.0000 |

- `redis/otterworks-dev-collab`: ModifyReplicationGroup replicas 1->2 ([`infrastructure/terraform/modules/cache/main.tf`](../../../../infrastructure/terraform/modules/cache/main.tf)).

### search-and-analytics

Worker session: `306fd43a813c44faba794ecda68a2b70`.

| Service | Baseline | Observed | Variance | Config | Demand | Unexplained | Claimable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| search-service | 0.0850 | 0.2040 | 0.1190 | 0.1020 | 0.0170 | 0.0000 | 0.1020 |
| analytics-service | 0.1100 | 0.2640 | 0.1540 | 0.1320 | 0.0220 | 0.0000 | 0.1320 |
| admin-service | 0.0500 | 0.0600 | 0.0100 | 0.0000 | 0.0100 | 0.0000 | 0.0000 |
| Untagged `DataTransfer-Regional-Bytes` | 0.0000 | 0.0900 | 0.0900 | 0.0000 | 0.0000 | 0.0900 | 0.0000 |

- `/otterworks/dev/search-service`: PutRetentionPolicy 7d->14d ([`infrastructure/terraform/main.tf`](../../../../infrastructure/terraform/main.tf)).
- `/otterworks/dev/analytics-service`: PutRetentionPolicy 7d->14d ([`infrastructure/terraform/main.tf`](../../../../infrastructure/terraform/main.tf)).
