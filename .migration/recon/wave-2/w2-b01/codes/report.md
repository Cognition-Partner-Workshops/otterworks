# Recon report: unit `codes`

- **Verdict: PASS** (values redacted)
- Mode: `live`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `dc03bd1e9c7b` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `d2d4d3b63667`
- Collections: `codes`
- Seed: `0`
- Generated: 2026-12-09T16:11:43.503972+00:00
- 1 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 1 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 3 | PASS |
| 2 | per_field_aggregates | 0 | PASS |
| 3 | keyed_diffs | 32 | PASS |
| 4 | app_level_parity | 9 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "codes": 32
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "codes.codeDesc"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "codes.codeDesc",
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
  "codes": {
    "mode": "full_diff",
    "population": 32,
    "duplicate_source_key_count": 0
  }
}
```
