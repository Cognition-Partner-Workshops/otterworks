# Recon report: unit `invoiceHeader`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `6c7d56a96d88` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `invoiceHeader`
- Seed: `0`
- Generated: 2026-12-09T20:02:05.855174+00:00
- 8 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 3 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 1 | PASS |
| 2 | per_field_aggregates | 2 | PASS |
| 3 | keyed_diffs | 1004 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "invoiceHeader": 18750
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "invoiceHeader.invoiceNo",
    "invoiceHeader.custId",
    "invoiceHeader.tenantId",
    "invoiceHeader.invoiceDt",
    "invoiceHeader.dueDt",
    "invoiceHeader.statusCd",
    "invoiceHeader.totalAmt",
    "invoiceHeader.batchNo"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "invoiceHeader.invoiceNo",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceHeader.custId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceHeader.tenantId",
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
  "invoiceHeader": {
    "mode": "stratified_sample",
    "population": 18750,
    "sampled": 1004,
    "coverage": 0.053547,
    "duplicate_source_key_count": 0
  }
}
```
