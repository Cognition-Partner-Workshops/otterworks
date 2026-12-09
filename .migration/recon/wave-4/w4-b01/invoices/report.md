# Recon report: unit `invoices`

- **Verdict: PASS** (values redacted)
- Mode: `live`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `036261e90539` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `0999b53e97f1`
- Collections: `invoices`
- Seed: `0`
- Generated: 2026-12-09T19:10:50.412918+00:00
- 6 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 2 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 10 | PASS |
| 2 | per_field_aggregates | 5 | PASS |
| 3 | keyed_diffs | 13 | PASS |
| 4 | app_level_parity | 5 | PASS |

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
    "mode": "full_diff",
    "population": 4,
    "duplicate_source_key_count": 0
  },
  "embeds_graded": {
    "invoices.lines": 4,
    "invoices.dunningAttempts": 1
  }
}
```
