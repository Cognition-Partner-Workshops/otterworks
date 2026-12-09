# Recon summary: `customerMaster` - **PASS**

- Mode: `continuous`
- Mapping `map-draft-2` / tolerances `tol-2` / seed `0`
- Generated: 2026-12-09T19:53:24.315058+00:00
- **WARNING: document field customerMaster.relatedAcctIds: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**
- **WARNING: document field customerMaster.childAcctIds: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**
- **WARNING: document field customerMaster.promoCodes: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**

| Tier | Checks | Result |
|---|---|---|
| 1 counts_through_mapping | 2 | PASS |
| 2 per_field_aggregates | 16 | PASS |
| 3 keyed_diffs | 1004 | PASS |

Full evidence: result.json, report.md (linked from the PR, not pasted).
