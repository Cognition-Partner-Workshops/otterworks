# Recon report: unit `U0-reference`

- **Verdict: PASS** (values redacted)
- Mode: `live`
- Mapping version: `map-1` (sha256 `b0ec53fe7aa2`)
- Tolerance version: `1` (sha256 `03b3c6cc0bc6`)
- Evidence: git `2ecb83ec63ae` (dirty) | source db `FREEPDB1` | source server `hmac-sha256:3858b3ec53eb6005` | ops sha256 `none`
- Collections: `codes`, `tenants`, `plans`
- Seed: `0`
- Generated: 2026-11-30T19:40:16.419861+00:00
- **WARNING: working tree dirty outside .migration/recon**
- **WARNING: Tier 4 not run: no app-level parity ops**
- 8 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 6 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 6 | PASS |
| 2 | per_field_aggregates | 6 | PASS |
| 3 | keyed_diffs | 105 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "codes": 32,
    "tenants": 70,
    "plans": 3
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "codes.code_type",
    "codes.code_desc",
    "tenants.name",
    "tenants.tax_exempt_yn",
    "plans.code",
    "plans.monthly_fee",
    "plans.overage_rate",
    "plans.active_yn"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "codes.code_type",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "codes.code_desc",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "tenants.name",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "tenants.tax_exempt_yn",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "plans.code",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "plans.active_yn",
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
  "codes": {
    "mode": "full_diff",
    "population": 32,
    "duplicate_source_key_count": 0
  },
  "tenants": {
    "mode": "full_diff",
    "population": 70,
    "duplicate_source_key_count": 0
  },
  "plans": {
    "mode": "full_diff",
    "population": 3,
    "duplicate_source_key_count": 0
  }
}
```
