# Recon report: unit `tenants`

- **Verdict: PASS** (values redacted)
- Mode: `live`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `593862e990d6` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `3e66a1f388d2`
- Collections: `tenants`
- Seed: `0`
- Generated: 2026-12-09T16:24:56.494785+00:00
- 2 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 1 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 3 | PASS |
| 2 | per_field_aggregates | 2 | PASS |
| 3 | keyed_diffs | 71 | PASS |
| 4 | app_level_parity | 2 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "tenants": 70
  },
  "embed_source_counts": {
    "tenants.notifications": 1
  }
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "tenants.name",
    "tenants.taxExempt"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "tenants.name",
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
  "tenants": {
    "mode": "full_diff",
    "population": 70,
    "duplicate_source_key_count": 0
  },
  "embeds_graded": {
    "tenants.notifications": 1
  }
}
```
