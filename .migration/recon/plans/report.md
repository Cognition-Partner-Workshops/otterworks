# Recon report: unit `plans`

- **Verdict: PASS** (values redacted)
- Mode: `live`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-1` (sha256 `dfe5fff007b5`)
- Evidence: git `b908e8bb0592` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `0e3f610de8a6`
- Collections: `plans`
- Seed: `0`
- Generated: 2026-12-08T21:34:46.299088+00:00
- 4 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 1 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 5 | PASS |
| 2 | per_field_aggregates | 5 | PASS |
| 3 | keyed_diffs | 3 | PASS |
| 4 | app_level_parity | 1 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "plans": 3
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "plans.code",
    "plans.monthlyFee",
    "plans.overageRate",
    "plans.active"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "plans.code",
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
  "plans": {
    "mode": "full_diff",
    "population": 3,
    "duplicate_source_key_count": 0
  }
}
```
