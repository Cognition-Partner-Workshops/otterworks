# Recon summary: `U3-billing-core` - **PASS**

- Mode: `live`
- Mapping `map-1` / tolerances `1` / seed `0`
- Generated: 2026-11-30T19:44:27.538615+00:00
- **WARNING: working tree dirty outside .migration/recon**
- **WARNING: UNVERIFIED collection subscriptions_hist: 0 source rows, key/shape/field rules unexercised**
- **WARNING: Tier 4 not run: no app-level parity ops**

| Tier | Checks | Result |
|---|---|---|
| 1 counts_through_mapping | 21 | PASS |
| 2 per_field_aggregates | 28 | PASS |
| 3 keyed_diffs | 981 | PASS |

Full evidence: result.json, report.md (linked from the PR, not pasted).
