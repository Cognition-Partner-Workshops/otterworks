# Recon summary: `U1-customers` - **PASS**

- Mode: `live`
- Mapping `map-1` / tolerances `1` / seed `0`
- Generated: 2026-11-30T19:41:13.567669+00:00
- **WARNING: working tree dirty outside .migration/recon**
- **WARNING: Tier 4 not run: no app-level parity ops**

| Tier | Checks | Result |
|---|---|---|
| 1 counts_through_mapping | 4 | PASS |
| 2 per_field_aggregates | 15 | PASS |
| 3 keyed_diffs | 33338 | PASS |

Full evidence: result.json, report.md (linked from the PR, not pasted).
