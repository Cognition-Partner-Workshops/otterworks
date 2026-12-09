# Recon report: unit `ratingResults`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `6c7d56a96d88` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `ratingResults`
- Seed: `0`
- Generated: 2026-12-09T20:08:15.495604+00:00
- 4 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 2 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 2 | PASS |
| 2 | per_field_aggregates | 6 | PASS |
| 3 | keyed_diffs | 6 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "ratingResults": 3
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "ratingResults.periodId",
    "ratingResults.subscriptionId",
    "ratingResults.overageAmount",
    "ratingResults.createdAt"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "ratingResults.periodId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "ratingResults.subscriptionId",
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
  "ratingResults": {
    "mode": "stratified_sample",
    "population": 3,
    "sampled": 3,
    "coverage": 1.0,
    "duplicate_source_key_count": 0
  }
}
```
