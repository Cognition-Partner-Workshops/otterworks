# Recon report: unit `slice-1`

- **PARITY NOT_RUN (mode live)**
- Mode: `live`
- Rerun posture: `first_run_baseline`
- Mapping version: `map-2026-12-02-v1`
- Tolerance version: `tol-2026-11-20-v1`
- Seed: `0`
- Tier 3 depth: `threshold`
- Generated: 2026-12-03T04:13:10.430903+00:00
- Cost: `{"source_statements": 40, "source_rows_fetched": 33338, "target_statements": 36, "target_rows_fetched": 33338, "elapsed_s": 199.712}`
- Rerun proof: passed=True fresh=pass evolved=unsupported

## Findings

- [structural] `customer_master` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 25001 rows, 25001 distinct keys
- [structural] `customer_master` trigger_missing: after delete row: source 1, target 0
- [structural] `customer_master` trigger_missing: after update row: source 1, target 0
- [structural] `customer_master` trigger_missing: before insert row: source 1, target 0
- [structural] `customer_master` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `customer_master` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `customer_master_hist` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys
- [structural] `customer_master_hist` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `customer_master_hist` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `entity_attr_value` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 8337 rows, 8337 distinct keys
- [structural] `entity_attr_value` trigger_missing: before insert row: source 1, target 0
- [structural] `entity_attr_value` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `entity_attr_value` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [evidence] `trg_customer_master_hist` routine_parity_missing: writing routine has no routine_parity row

| Tier | Name | Checks | Result |
|---|---|---|---|
| 0 | structural_parity | 3 | FAIL (10 findings) + 3 info |
| 1 | counts_through_mapping | 3 | PASS |
| 2 | per_field_aggregates | 320 | PASS |
| 3 | keyed_diffs | 33338 | PASS |

## Tier 0 coverage
```json
{
  "customer_master": {
    "source": {
      "table_type": null,
      "primary_key": [
        "cust_id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "cust_id"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {
        "trg_customer_master_seq": [
          "before",
          [
            "insert"
          ],
          "row"
        ],
        "trg_customer_master_hist": [
          "after",
          [
            "update",
            "delete"
          ],
          "row"
        ]
      },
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
        "cust_id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "cust_id"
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
  "customer_master_hist": {
    "source": {
      "table_type": null,
      "primary_key": [
        "hist_id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "hist_id"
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
        "hist_id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "hist_id"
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
  "entity_attr_value": {
    "source": {
      "table_type": null,
      "primary_key": [
        "eav_id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "attr_name",
        "eav_id",
        "entity_id",
        "entity_type"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {
        "trg_entity_attr_value_seq": [
          "before",
          [
            "insert"
          ],
          "row"
        ]
      },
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
        "eav_id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "attr_name",
        "eav_id",
        "entity_id",
        "entity_type"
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
    "customer_master": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 25001 rows, 25001 distinct keys"
      ],
      "triggers": [
        "after delete row: source 1, target 0",
        "after update row: source 1, target 0",
        "before insert row: source 1, target 0"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "customer_master_hist": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "entity_attr_value": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 8337 rows, 8337 distinct keys"
      ],
      "triggers": [
        "before insert row: source 1, target 0"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    }
  },
  "platform_inherent": [
    {
      "object": "customer_master",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 25001 rows, 25001 distinct keys"
    },
    {
      "object": "customer_master_hist",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys"
    },
    {
      "object": "entity_attr_value",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 8337 rows, 8337 distinct keys"
    }
  ],
  "dictionary": {
    "source": "live",
    "target": "live"
  }
}
```

## Tier 0 findings (13)
- `customer_master` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 25001 rows, 25001 distinct keys
- `customer_master` trigger_missing: after delete row: source 1, target 0
- `customer_master` trigger_missing: after update row: source 1, target 0
- `customer_master` trigger_missing: before insert row: source 1, target 0
- `customer_master` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `customer_master` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `customer_master_hist` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys
- `customer_master_hist` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `customer_master_hist` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `entity_attr_value` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 8337 rows, 8337 distinct keys
- `entity_attr_value` trigger_missing: before insert row: source 1, target 0
- `entity_attr_value` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `entity_attr_value` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart

## Tier 1 coverage
```json
{
  "source_counts": {
    "OW_BILLING.CUSTOMER_MASTER": 25001,
    "OW_BILLING.CUSTOMER_MASTER_HIST": 0,
    "OW_BILLING.ENTITY_ATTR_VALUE": 8337
  }
}
```

## Tier 3 coverage
```json
{
  "customer_master": {
    "mode": "full_diff",
    "population": 25001,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "customer_master_hist": {
    "mode": "full_diff",
    "population": 0,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "entity_attr_value": {
    "mode": "full_diff",
    "population": 8337,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  }
}
```
