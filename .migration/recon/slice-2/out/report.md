# Recon report: unit `slice-2`

- **PARITY PASS (mode live)**
- Mode: `live`
- Rerun posture: `first_run_baseline`
- Mapping version: `map-2026-12-02-v1`
- Tolerance version: `tol-2026-11-20-v1`
- Seed: `0`
- Tier 3 depth: `threshold`
- Generated: 2026-12-03T04:32:24.905080+00:00
- Cost: `{"source_statements": 27, "source_rows_fetched": 168750, "target_statements": 24, "target_rows_fetched": 168750, "elapsed_s": 236.038}`
- Rerun proof: passed=True fresh=pass evolved=unsupported

## Findings

- [structural] `invoice_header` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 18750 rows, 18750 distinct keys
- [structural] `invoice_header` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `invoice_header` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `invoice_line` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 150000 rows, 150000 distinct keys
- [structural] `invoice_line` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `invoice_line` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart

| Tier | Name | Checks | Result |
|---|---|---|---|
| 0 | structural_parity | 2 | FAIL (4 findings) + 2 info |
| 1 | counts_through_mapping | 2 | PASS |
| 2 | per_field_aggregates | 29 | PASS |
| 3 | keyed_diffs | 168750 | PASS |

## Tier 0 coverage
```json
{
  "invoice_header": {
    "source": {
      "table_type": null,
      "primary_key": [
        "invoice_id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "invoice_id"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {},
      "grants": {
        "ow_billing_ro": [
          "select"
        ]
      },
      "unsupported": [],
      "privilege_denied": []
    },
    "target": {
      "table_type": "MANAGED",
      "primary_key": [],
      "primary_key_informational": [
        "invoice_id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "invoice_id"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {},
      "grants": {
        "bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d": [
          "modify",
          "select"
        ]
      },
      "unsupported": [
        "indexes"
      ],
      "privilege_denied": []
    },
    "identity": null
  },
  "invoice_line": {
    "source": {
      "table_type": null,
      "primary_key": [
        "line_id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "line_id"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {},
      "grants": {
        "ow_billing_ro": [
          "select"
        ]
      },
      "unsupported": [],
      "privilege_denied": []
    },
    "target": {
      "table_type": "MANAGED",
      "primary_key": [],
      "primary_key_informational": [
        "line_id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "line_id"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {},
      "grants": {
        "bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d": [
          "modify",
          "select"
        ]
      },
      "unsupported": [
        "indexes"
      ],
      "privilege_denied": []
    },
    "identity": null
  },
  "structural_checks": {
    "constraints": "checked",
    "triggers": "checked",
    "indexes": "unsupported",
    "sequences_identity": "checked",
    "grants": "direct_only"
  },
  "structural_diff": {
    "invoice_header": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 18750 rows, 18750 distinct keys"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "invoice_line": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 150000 rows, 150000 distinct keys"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    }
  },
  "platform_inherent": [
    {
      "object": "invoice_header",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 18750 rows, 18750 distinct keys"
    },
    {
      "object": "invoice_line",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 150000 rows, 150000 distinct keys"
    }
  ],
  "dictionary": {
    "source": "live",
    "target": "live"
  }
}
```

## Tier 0 findings (6)
- `invoice_header` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 18750 rows, 18750 distinct keys
- `invoice_header` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `invoice_header` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `invoice_line` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 150000 rows, 150000 distinct keys
- `invoice_line` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `invoice_line` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart

## Tier 1 coverage
```json
{
  "source_counts": {
    "OW_BILLING.INVOICE_HEADER": 18750,
    "OW_BILLING.INVOICE_LINE": 150000
  }
}
```

## Tier 3 coverage
```json
{
  "invoice_header": {
    "mode": "full_diff",
    "population": 18750,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "invoice_line": {
    "mode": "full_diff",
    "population": 150000,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  }
}
```
