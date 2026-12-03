# Recon report: unit `slice-0`

- **PARITY NOT_RUN (mode live)**
- Mode: `live`
- Rerun posture: `first_run_baseline`
- Mapping version: `map-2026-12-02-v1`
- Tolerance version: `tol-2026-11-20-v1`
- Seed: `0`
- Tier 3 depth: `threshold`
- Generated: 2026-12-03T04:09:48.967948+00:00
- Cost: `{"source_statements": 40, "source_rows_fetched": 105, "target_statements": 36, "target_rows_fetched": 105, "elapsed_s": 13.836}`
- Rerun proof: passed=True fresh=pass evolved=unsupported

## Findings

- [structural] `codes` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 32 rows, 32 distinct keys
- [structural] `codes` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `codes` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `tenants` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys
- [structural] `tenants` unique_missing: source unique ('name',) has no target unique ('name',)
- [structural] `tenants` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `tenants` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `plans` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys
- [structural] `plans` unique_missing: source unique ('code',) has no target unique ('code',)
- [structural] `plans` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `plans` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [evidence] `pkg_dunning.sp_suspend_overdue` routine_parity_missing: writing routine has no routine_parity row

| Tier | Name | Checks | Result |
|---|---|---|---|
| 0 | structural_parity | 3 | FAIL (8 findings) + 3 info |
| 1 | counts_through_mapping | 3 | PASS |
| 2 | per_field_aggregates | 14 | PASS |
| 3 | keyed_diffs | 105 | PASS |

## Tier 0 coverage
```json
{
  "codes": {
    "source": {
      "table_type": null,
      "primary_key": [
        "code_type",
        "code_val"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "code_desc",
        "code_type",
        "code_val"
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
        "code_type",
        "code_val"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "code_desc",
        "code_type",
        "code_val"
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
  "tenants": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [
        [
          "name"
        ]
      ],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "name",
        "status_cd",
        "tax_exempt_yn"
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
        "id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "name",
        "status_cd",
        "tax_exempt_yn"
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
  "plans": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [
        [
          "code"
        ]
      ],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "active_yn",
        "code",
        "id",
        "included_units",
        "monthly_fee",
        "overage_rate",
        "tier_cd"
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
        "id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "active_yn",
        "code",
        "id",
        "included_units",
        "monthly_fee",
        "overage_rate",
        "tier_cd"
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
    "codes": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 32 rows, 32 distinct keys"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "tenants": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys",
        "source unique ('name',) has no target unique ('name',)"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "plans": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys",
        "source unique ('code',) has no target unique ('code',)"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    }
  },
  "platform_inherent": [
    {
      "object": "codes",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 32 rows, 32 distinct keys"
    },
    {
      "object": "tenants",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys"
    },
    {
      "object": "plans",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys"
    }
  ],
  "dictionary": {
    "source": "live",
    "target": "live"
  }
}
```

## Tier 0 findings (11)
- `codes` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 32 rows, 32 distinct keys
- `codes` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `codes` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `tenants` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys
- `tenants` unique_missing: source unique ('name',) has no target unique ('name',)
- `tenants` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `tenants` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `plans` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys
- `plans` unique_missing: source unique ('code',) has no target unique ('code',)
- `plans` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `plans` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart

## Tier 1 coverage
```json
{
  "source_counts": {
    "OW_BILLING.CODES": 32,
    "OW_BILLING.TENANTS": 70,
    "OW_BILLING.PLANS": 3
  }
}
```

## Tier 3 coverage
```json
{
  "codes": {
    "mode": "full_diff",
    "population": 32,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "tenants": {
    "mode": "full_diff",
    "population": 70,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "plans": {
    "mode": "full_diff",
    "population": 3,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  }
}
```
