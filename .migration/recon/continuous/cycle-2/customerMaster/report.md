# Recon report: unit `customerMaster`

- **Verdict: PASS** (values redacted)
- Mode: `continuous`
- Mapping version: `map-draft-2` (sha256 `ca9c4ea57281`)
- Tolerance version: `tol-2` (sha256 `2b53516a3e97`)
- Evidence: git `9406e15238d2` | source db `FREEPDB1` | source server `hmac-sha256:70521c21f5967900` | ops sha256 `none`
- Collections: `customerMaster`
- Seed: `0`
- Generated: 2026-12-09T19:53:24.315058+00:00
- **WARNING: document field customerMaster.relatedAcctIds: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**
- **WARNING: document field customerMaster.childAcctIds: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**
- **WARNING: document field customerMaster.promoCodes: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population**
- 155 fields: Tier 2 aggregates deferred to Tier 3 (rules change the value)
- 113 string fields: min/max/distinct deferred to Tier 3

| Tier | Name | Checks | Result |
|---|---|---|---|
| 1 | counts_through_mapping | 2 | PASS |
| 2 | per_field_aggregates | 16 | PASS |
| 3 | keyed_diffs | 1004 | PASS |

## Tier 1 coverage
```json
{
  "source_counts": {
    "customerMaster": 25001
  },
  "embed_source_counts": {}
}
```

## Tier 2 coverage
```json
{
  "deferred_to_tier3": [
    "customerMaster.custSeqNo",
    "customerMaster.tenantId",
    "customerMaster.custNo",
    "customerMaster.custName",
    "customerMaster.custNameUpper",
    "customerMaster.legalName",
    "customerMaster.dbaName",
    "customerMaster.addrLine1",
    "customerMaster.addrLine2",
    "customerMaster.addrLine3",
    "customerMaster.addrLine4",
    "customerMaster.addrLine5",
    "customerMaster.addrLine6",
    "customerMaster.city",
    "customerMaster.stateCd",
    "customerMaster.zip",
    "customerMaster.zip4",
    "customerMaster.countryCd",
    "customerMaster.mailAddrLine1",
    "customerMaster.mailAddrLine2",
    "customerMaster.mailAddrLine3",
    "customerMaster.mailAddrLine4",
    "customerMaster.mailAddrLine5",
    "customerMaster.mailAddrLine6",
    "customerMaster.mailCity",
    "customerMaster.mailStateCd",
    "customerMaster.mailZip",
    "customerMaster.phone1",
    "customerMaster.phone2",
    "customerMaster.phone3",
    "customerMaster.phone4",
    "customerMaster.phone1TypeCd",
    "customerMaster.phone2TypeCd",
    "customerMaster.phone3TypeCd",
    "customerMaster.phone4TypeCd",
    "customerMaster.fax",
    "customerMaster.email1",
    "customerMaster.email2",
    "customerMaster.email3",
    "customerMaster.signupDt",
    "customerMaster.lastActivityDt",
    "customerMaster.lastInvoiceDt",
    "customerMaster.lastPaymentDt",
    "customerMaster.terminateDt",
    "customerMaster.statusCd",
    "customerMaster.subStatusCd",
    "customerMaster.custTypeCd",
    "customerMaster.segmentCd",
    "customerMaster.regionCd",
    "customerMaster.territoryCd",
    "customerMaster.channelCd",
    "customerMaster.rateClassCd",
    "customerMaster.taxExempt",
    "customerMaster.creditHold",
    "customerMaster.dunningExempt",
    "customerMaster.vip",
    "customerMaster.curBalAmt",
    "customerMaster.pastDueAmt",
    "customerMaster.ytdBilledAmt",
    "customerMaster.ltdBilledAmt",
    "customerMaster.ytdPaidAmt",
    "customerMaster.creditLimitAmt",
    "customerMaster.relatedAcctIds",
    "customerMaster.childAcctIds",
    "customerMaster.promoCodes",
    "customerMaster.contactNotes",
    "customerMaster.legacySysKey",
    "customerMaster.mainframeAcctNo",
    "customerMaster.conversionBatchNo",
    "customerMaster.flag01",
    "customerMaster.flag02",
    "customerMaster.flag03",
    "customerMaster.flag04",
    "customerMaster.flag05",
    "customerMaster.flag06",
    "customerMaster.flag07",
    "customerMaster.flag08",
    "customerMaster.flag09",
    "customerMaster.flag10",
    "customerMaster.flag11",
    "customerMaster.flag12",
    "customerMaster.flag13",
    "customerMaster.flag14",
    "customerMaster.flag15",
    "customerMaster.flag16",
    "customerMaster.flag17",
    "customerMaster.flag18",
    "customerMaster.flag19",
    "customerMaster.flag20",
    "customerMaster.udf01",
    "customerMaster.udf02",
    "customerMaster.udf03",
    "customerMaster.udf04",
    "customerMaster.udf05",
    "customerMaster.udf06",
    "customerMaster.udf07",
    "customerMaster.udf08",
    "customerMaster.udf09",
    "customerMaster.udf10",
    "customerMaster.udf11",
    "customerMaster.udf12",
    "customerMaster.udf13",
    "customerMaster.udf14",
    "customerMaster.udf15",
    "customerMaster.udf16",
    "customerMaster.udf17",
    "customerMaster.udf18",
    "customerMaster.udf19",
    "customerMaster.udf20",
    "customerMaster.udf21",
    "customerMaster.udf22",
    "customerMaster.udf23",
    "customerMaster.udf24",
    "customerMaster.udf25",
    "customerMaster.udf26",
    "customerMaster.udf27",
    "customerMaster.udf28",
    "customerMaster.udf29",
    "customerMaster.udf30",
    "customerMaster.udf31",
    "customerMaster.udf32",
    "customerMaster.udf33",
    "customerMaster.udf34",
    "customerMaster.udf35",
    "customerMaster.udf36",
    "customerMaster.udf37",
    "customerMaster.udf38",
    "customerMaster.udf39",
    "customerMaster.udf40",
    "customerMaster.udfAmt01",
    "customerMaster.udfAmt02",
    "customerMaster.udfAmt03",
    "customerMaster.udfAmt04",
    "customerMaster.udfAmt05",
    "customerMaster.udfAmt06",
    "customerMaster.udfAmt07",
    "customerMaster.udfAmt08",
    "customerMaster.udfAmt09",
    "customerMaster.udfAmt10",
    "customerMaster.udfDt01",
    "customerMaster.udfDt02",
    "customerMaster.udfDt03",
    "customerMaster.udfDt04",
    "customerMaster.udfDt05",
    "customerMaster.udfDt06",
    "customerMaster.udfDt07",
    "customerMaster.udfDt08",
    "customerMaster.udfDt09",
    "customerMaster.udfDt10",
    "customerMaster.createdBy",
    "customerMaster.createdDt",
    "customerMaster.updatedBy",
    "customerMaster.updatedDt",
    "customerMaster.rowVersionNo",
    "customerMaster.signupDtRaw"
  ],
  "string_aggregates_deferred_to_tier3": [
    {
      "field": "customerMaster.tenantId",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.custNo",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.custName",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.custNameUpper",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.legalName",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.dbaName",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.addrLine1",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.addrLine2",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.addrLine3",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.addrLine4",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.addrLine5",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.addrLine6",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.city",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.stateCd",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.zip",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.zip4",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.countryCd",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailAddrLine1",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailAddrLine2",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailAddrLine3",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailAddrLine4",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailAddrLine5",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailAddrLine6",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailCity",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailStateCd",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mailZip",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.phone1",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.phone2",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.phone3",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.phone4",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.fax",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.email1",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.email2",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.email3",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.relatedAcctIds",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.childAcctIds",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.promoCodes",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.contactNotes",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.legacySysKey",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.mainframeAcctNo",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag01",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag02",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag03",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag04",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag05",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag06",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag07",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag08",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag09",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag10",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag11",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag12",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag13",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag14",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag15",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag16",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag17",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag18",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag19",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.flag20",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf01",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf02",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf03",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf04",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf05",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf06",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf07",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf08",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf09",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf10",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf11",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf12",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf13",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf14",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf15",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf16",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf17",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf18",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf19",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf20",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf21",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf22",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf23",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf24",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf25",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf26",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf27",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf28",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf29",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf30",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf31",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf32",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf33",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf34",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf35",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf36",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf37",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf38",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf39",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udf40",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt01",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt02",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt03",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt04",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt05",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt06",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt07",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt08",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt09",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.udfDt10",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.createdBy",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.updatedBy",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    },
    {
      "field": "customerMaster.signupDtRaw",
      "stats": [
        "min",
        "max",
        "distinct_count"
      ]
    }
  ],
  "document_aggregates_deferred_to_tier3": [
    {
      "field": "customerMaster.relatedAcctIds",
      "key": "customerMaster"
    },
    {
      "field": "customerMaster.childAcctIds",
      "key": "customerMaster"
    },
    {
      "field": "customerMaster.promoCodes",
      "key": "customerMaster"
    }
  ],
  "fields_fully_deferred": 139
}
```

## Tier 3 coverage
```json
{
  "customerMaster": {
    "mode": "stratified_sample",
    "population": 25001,
    "sampled": 1004,
    "coverage": 0.040158,
    "duplicate_source_key_count": 0
  }
}
```
