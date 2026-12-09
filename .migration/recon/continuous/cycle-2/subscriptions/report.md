# Recon report: unit `subscriptions`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `9406e15238d2` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `subscriptions`
- Seed: `0`
- Generated: 2026-12-09T19:56:51.330682+00:00
- 5 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 2 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 4 | PASS |
| 2 | per_field_aggregates | 2 | PASS |
| 3 | keyed_diffs | 140 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "subscriptions": 70
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "subscriptions.tenantId",
    "subscriptions.planId",
    "subscriptions.startsOn",
    "subscriptions.endsOn",
    "subscriptions.suspendedOn"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "subscriptions.tenantId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "subscriptions.planId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "fields_fully_deferred": 4
}
```

## Tier 3 coverage
```json
{
  "subscriptions": {
    "mode": "stratified_sample",
    "population": 70,
    "sampled": 70,
    "coverage": 1.0,
    "duplicate_source_key_count": 0
  }
}
```
