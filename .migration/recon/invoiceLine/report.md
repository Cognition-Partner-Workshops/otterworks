# Recon report: unit `invoiceLine`

- **Verdict: PASS** (values redacted)
- Mode: `live`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-1` (sha256 `dfe5fff007b5`)
- Evidence: git `9e8ee5b8d14a` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `181311bd7960`
- Collections: `invoiceLine`
- Seed: `0`
- Generated: 2026-12-09T03:17:51.456342+00:00
- **WARNING: document field invoiceLine.glAcct: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**
- 19 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 10 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 1 | PASS |
| 2 | per_field_aggregates | 3 | PASS |
| 3 | keyed_diffs | 1004 | PASS |
| 4 | app_level_parity | 1 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "invoiceLine": 150000
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "invoiceLine.invoiceNo",
    "invoiceLine.invoiceId",
    "invoiceLine.custId",
    "invoiceLine.custNo",
    "invoiceLine.custName",
    "invoiceLine.tenantId",
    "invoiceLine.lineNo",
    "invoiceLine.lineTypeCd",
    "invoiceLine.itemDesc",
    "invoiceLine.qty",
    "invoiceLine.unitPrice",
    "invoiceLine.amount",
    "invoiceLine.taxAmt",
    "invoiceLine.invoiceDt",
    "invoiceLine.servicePeriod",
    "invoiceLine.posted",
    "invoiceLine.glAcct",
    "invoiceLine.batchNo",
    "invoiceLine.srcSystem"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "invoiceLine.invoiceNo",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.invoiceId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.custId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.custNo",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.custName",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.tenantId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.itemDesc",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.servicePeriod",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.glAcct",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "invoiceLine.srcSystem",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "document_aggregates_deferred_to_tier3": [
    {
      "field": "invoiceLine.glAcct",
      "key": "invoiceLine"
    }
  ],
  "fields_fully_deferred": 16
}
```

## Tier 3 coverage
```json
{
  "invoiceLine": {
    "mode": "stratified_sample",
    "population": 150000,
    "sampled": 1004,
    "coverage": 0.006693,
    "duplicate_source_key_count": 0
  }
}
```
