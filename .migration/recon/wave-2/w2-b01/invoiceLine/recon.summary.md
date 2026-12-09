# Recon summary: `invoiceLine` - **PASS**

- Mode: `live`
- Mapping `map-draft-2` / tolerances `tol-2` / seed `0`
- Generated: 2026-12-09T16:16:58.166960+00:00

| Tier | Checks | Result |
|---|---|---|
| 1 counts_through_mapping | 1 | PASS |
| 2 per_field_aggregates | 3 | PASS |
| 3 keyed_diffs | 150000 | PASS |
| 4 app_level_parity | 9 | PASS |

Full evidence: result.json, report.md (linked from the PR, not pasted).
