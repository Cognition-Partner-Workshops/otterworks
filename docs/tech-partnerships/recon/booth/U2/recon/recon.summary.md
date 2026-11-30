# Recon summary: `U2-invoices` - **PASS**

- Mode: `live`
- Mapping `map-1` / tolerances `1` / seed `0`
- Generated: 2026-11-30T19:41:51.418250+00:00
- **WARNING: embed invoices.lines: scoped by a where-predicate; extra target elements not checked**
- **WARNING: working tree dirty outside .migration/recon**
- **WARNING: Tier 4 not run: no app-level parity ops**

| Tier | Checks | Result |
|---|---|---|
| 1 counts_through_mapping | 6 | PASS |
| 2 per_field_aggregates | 5 | PASS |
| 3 keyed_diffs | 168750 | PASS |

Full evidence: result.json, report.md (linked from the PR, not pasted).
