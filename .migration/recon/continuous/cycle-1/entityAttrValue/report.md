# Recon report: unit `entityAttrValue`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `3057ecf3a5d5` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `entityAttrValue`
- Seed: `0`
- Generated: 2026-12-09T19:39:21.104280+00:00
- 6 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 5 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 2 | PASS |
| 2 | per_field_aggregates | 0 | PASS |
| 3 | keyed_diffs | 1003 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "entityAttrValue": 8337
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "entityAttrValue.entityType",
    "entityAttrValue.entityId",
    "entityAttrValue.attrName",
    "entityAttrValue.attrValue",
    "entityAttrValue.attrType",
    "entityAttrValue.createdDt"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "entityAttrValue.entityType",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "entityAttrValue.entityId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "entityAttrValue.attrName",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "entityAttrValue.attrValue",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "entityAttrValue.attrType",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "fields_fully_deferred": 6
}
```

## Tier 3 coverage
```json
{
  "entityAttrValue": {
    "mode": "stratified_sample",
    "population": 8337,
    "sampled": 1003,
    "coverage": 0.120307,
    "duplicate_source_key_count": 0
  }
}
```
