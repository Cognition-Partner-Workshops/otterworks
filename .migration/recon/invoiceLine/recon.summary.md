# Recon summary: `invoiceLine` - **PASS**

- Mode: `live`
- Mapping `map-draft-2` / tolerances `tol-1` / seed `0`
- Generated: 2026-12-09T03:17:51.456342+00:00
- **WARNING: document field invoiceLine.glAcct: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**

| Tier | Checks | Result |
|---|---|---|
| 1 counts_through_mapping | 1 | PASS |
| 2 per_field_aggregates | 3 | PASS |
| 3 keyed_diffs | 1004 | PASS |
| 4 app_level_parity | 1 | PASS |

Full evidence: result.json, report.md (linked from the PR, not pasted).
