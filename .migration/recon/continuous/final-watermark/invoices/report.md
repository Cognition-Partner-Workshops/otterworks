# Recon report: unit `invoices`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `ab24d4de0cd8` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `invoices`
- Seed: `0`
- Generated: 2026-12-09T22:09:38.381359+00:00
- 6 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 2 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 10 | PASS |
| 2 | per_field_aggregates | 5 | PASS |
| 3 | keyed_diffs | 13 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "invoices": 4
  },
  "embed_source_counts": {
    "invoices.lines": 4,
    "invoices.dunningAttempts": 1
  }
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "invoices.tenantId",
    "invoices.periodId",
    "invoices.issuedAt",
    "invoices.subtotal",
    "invoices.tax",
    "invoices.total"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "invoices.tenantId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoices.periodId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "fields_fully_deferred": 2
}
```

## Tier 3 coverage
```json
{
  "invoices": {
    "mode": "stratified_sample",
    "population": 4,
    "sampled": 4,
    "coverage": 1.0,
    "duplicate_source_key_count": 0
  },
  "embeds_graded": {
    "invoices.lines": 4,
    "invoices.dunningAttempts": 1
  }
}
```
