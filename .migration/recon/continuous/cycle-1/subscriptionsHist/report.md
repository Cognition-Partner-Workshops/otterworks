# Recon report: unit `subscriptionsHist`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `3057ecf3a5d5` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `subscriptionsHist`
- Seed: `0`
- Generated: 2026-12-09T19:44:20.247853+00:00
- 9 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 4 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 1 | PASS |
| 2 | per_field_aggregates | 1 | PASS |
| 3 | keyed_diffs | 0 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "subscriptionsHist": 0
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "subscriptionsHist.histDt",
    "subscriptionsHist.histOp",
    "subscriptionsHist.id",
    "subscriptionsHist.tenantId",
    "subscriptionsHist.planId",
    "subscriptionsHist.startsOn",
    "subscriptionsHist.endsOn",
    "subscriptionsHist.statusCd",
    "subscriptionsHist.suspendedOn"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "subscriptionsHist.histOp",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "subscriptionsHist.id",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "subscriptionsHist.tenantId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "subscriptionsHist.planId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "fields_fully_deferred": 8
}
```

## Tier 3 coverage
```json
{
  "subscriptionsHist": {
    "mode": "full_diff",
    "population": 0,
    "duplicate_source_key_count": 0
  }
}
```
