# Recon report: unit `ratingPeriods`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `ab24d4de0cd8` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `ratingPeriods`
- Seed: `0`
- Generated: 2026-12-09T22:09:00.060230+00:00
- 3 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 1 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 2 | PASS |
| 2 | per_field_aggregates | 2 | PASS |
| 3 | keyed_diffs | 3 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "ratingPeriods": 3
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "ratingPeriods.tenantId",
    "ratingPeriods.periodStart",
    "ratingPeriods.periodEnd"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "ratingPeriods.tenantId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "fields_fully_deferred": 1
}
```

## Tier 3 coverage
```json
{
  "ratingPeriods": {
    "mode": "stratified_sample",
    "population": 3,
    "sampled": 3,
    "coverage": 1.0,
    "duplicate_source_key_count": 0
  }
}
```
