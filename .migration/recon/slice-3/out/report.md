# Recon report: unit `slice-3`

- **PARITY NOT_RUN (mode live)**
- Mode: `live`
- Rerun posture: `first_run_baseline`
- Mapping version: `map-2026-12-02-v1`
- Tolerance version: `tol-2026-11-20-v1`
- Seed: `0`
- Tier 3 depth: `threshold`
- Generated: 2026-12-03T04:17:40.131931+00:00
- Cost: `{"source_statements": 144, "source_rows_fetched": 908, "target_statements": 132, "target_rows_fetched": 908, "elapsed_s": 46.475}`
- Rerun proof: passed=True fresh=pass evolved=unsupported

## Findings

- [structural] `subscriptions` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys
- [structural] `subscriptions` trigger_missing: after delete row: source 1, target 0
- [structural] `subscriptions` trigger_missing: after update row: source 1, target 0
- [structural] `subscriptions` trigger_missing: before update row: source 1, target 0
- [structural] `subscriptions` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `subscriptions` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `subscriptions_hist` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys
- [structural] `subscriptions_hist` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `subscriptions_hist` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `usage_events` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 817 rows, 817 distinct keys
- [structural] `usage_events` trigger_missing: before insert row: source 1, target 0
- [structural] `usage_events` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `usage_events` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `rating_periods` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys
- [structural] `rating_periods` unique_missing: source unique ('tenant_id', 'period_start') has no target unique ('tenant_id', 'period_start')
- [structural] `rating_periods` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `rating_periods` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `rating_results` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys
- [structural] `rating_results` foreign_key_missing: source FK ('period_id',) -> ow_billing.rating_periods('id',) expected on target as (('period_id',), 'rating_periods', ('id',))
- [structural] `rating_results` foreign_key_missing: source FK ('subscription_id',) -> ow_billing.subscriptions('id',) expected on target as (('subscription_id',), 'subscriptions', ('id',))
- [structural] `rating_results` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `rating_results` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `invoices` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys
- [structural] `invoices` foreign_key_missing: source FK ('period_id',) -> ow_billing.rating_periods('id',) expected on target as (('period_id',), 'rating_periods', ('id',))
- [structural] `invoices` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `invoices` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `invoice_lines` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys
- [structural] `invoice_lines` unique_missing: source unique ('invoice_id', 'line_no') has no target unique ('invoice_id', 'line_no')
- [structural] `invoice_lines` foreign_key_missing: source FK ('invoice_id',) -> ow_billing.invoices('id',) expected on target as (('invoice_id',), 'invoices', ('id',))
- [structural] `invoice_lines` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `invoice_lines` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `credit_notes` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 5 rows, 5 distinct keys
- [structural] `credit_notes` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `credit_notes` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `dunning_attempts` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys
- [structural] `dunning_attempts` unique_missing: source unique ('invoice_id', 'attempt_no') has no target unique ('invoice_id', 'attempt_no')
- [structural] `dunning_attempts` foreign_key_missing: source FK ('invoice_id',) -> ow_billing.invoices('id',) expected on target as (('invoice_id',), 'invoices', ('id',))
- [structural] `dunning_attempts` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `dunning_attempts` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `notifications` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys
- [structural] `notifications` unique_missing: source unique ('tenant_id', 'kind_cd', 'sent_at') has no target unique ('tenant_id', 'kind_cd', 'sent_at')
- [structural] `notifications` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `notifications` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [structural] `billing_audit_log` primary_key_informational_only: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys
- [structural] `billing_audit_log` trigger_missing: before insert row: source 1, target 0
- [structural] `billing_audit_log` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- [privilege_visibility] `billing_audit_log` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- [evidence] `pkg_dunning.sp_schedule_dunning` routine_parity_missing: writing routine has no routine_parity row
- [evidence] `pkg_dunning.sp_suspend_overdue` routine_parity_missing: writing routine has no routine_parity row
- [evidence] `pkg_invoicing.sp_issue_invoice` routine_parity_missing: writing routine has no routine_parity row
- ... 4 more in result.json

| Tier | Name | Checks | Result |
|---|---|---|---|
| 0 | structural_parity | 11 | FAIL (36 findings) + 11 info |
| 1 | counts_through_mapping | 11 | PASS |
| 2 | per_field_aggregates | 68 | PASS |
| 3 | keyed_diffs | 908 | PASS |

## Tier 0 coverage
```json
{
  "foreign_keys_out_of_scope": [
    "subscriptions: ('plan_id',) -> ow_billing.plans",
    "subscriptions: ('tenant_id',) -> ow_billing.tenants",
    "usage_events: ('tenant_id',) -> ow_billing.tenants",
    "rating_periods: ('tenant_id',) -> ow_billing.tenants",
    "invoices: ('tenant_id',) -> ow_billing.tenants",
    "credit_notes: ('tenant_id',) -> ow_billing.tenants",
    "dunning_attempts: ('tenant_id',) -> ow_billing.tenants",
    "notifications: ('tenant_id',) -> ow_billing.tenants"
  ],
  "subscriptions": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "plan_id"
          ],
          "ow_billing.plans",
          [
            "id"
          ],
          "no action",
          "no action"
        ],
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "plan_id",
        "starts_on",
        "status_cd",
        "tenant_id"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {
        "trg_subscriptions_hist": [
          "after",
          [
            "update",
            "delete"
          ],
          "row"
        ],
        "trg_sub_no_uncancel": [
          "before",
          [
            "update"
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
        "id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "plan_id",
        "starts_on",
        "status_cd",
        "tenant_id"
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
  "subscriptions_hist": {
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
  "usage_events": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "kind_cd",
        "occurred_at",
        "tenant_id",
        "units"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {
        "trg_usage_events_check": [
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
        "id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "kind_cd",
        "occurred_at",
        "tenant_id",
        "units"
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
  "rating_periods": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [
        [
          "tenant_id",
          "period_start"
        ]
      ],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "period_end",
        "period_start",
        "tenant_id"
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
        "period_end",
        "period_start",
        "tenant_id"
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
  "rating_results": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "period_id"
          ],
          "ow_billing.rating_periods",
          [
            "id"
          ],
          "no action",
          "no action"
        ],
        [
          [
            "subscription_id"
          ],
          "ow_billing.subscriptions",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "billable_units",
        "created_at",
        "id",
        "overage_amount",
        "period_id",
        "quota_units",
        "rollover_units",
        "subscription_id",
        "used_units"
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
        "billable_units",
        "created_at",
        "id",
        "overage_amount",
        "period_id",
        "quota_units",
        "rollover_units",
        "subscription_id",
        "used_units"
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
  "invoices": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "period_id"
          ],
          "ow_billing.rating_periods",
          [
            "id"
          ],
          "no action",
          "no action"
        ],
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "issued_at",
        "period_id",
        "status_cd",
        "subtotal",
        "tax",
        "tenant_id",
        "total"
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
        "issued_at",
        "period_id",
        "status_cd",
        "subtotal",
        "tax",
        "tenant_id",
        "total"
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
  "invoice_lines": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [
        [
          "invoice_id",
          "line_no"
        ]
      ],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "invoice_id"
          ],
          "ow_billing.invoices",
          [
            "id"
          ],
          "no action",
          "cascade"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "amount",
        "description",
        "id",
        "invoice_id",
        "line_no",
        "line_type"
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
        "amount",
        "description",
        "id",
        "invoice_id",
        "line_no",
        "line_type"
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
  "credit_notes": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "amount",
        "id",
        "issued_on",
        "remaining_amount",
        "tenant_id"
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
        "amount",
        "id",
        "issued_on",
        "remaining_amount",
        "tenant_id"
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
  "dunning_attempts": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [
        [
          "invoice_id",
          "attempt_no"
        ]
      ],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "invoice_id"
          ],
          "ow_billing.invoices",
          [
            "id"
          ],
          "no action",
          "no action"
        ],
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "attempt_no",
        "id",
        "invoice_id",
        "scheduled_for",
        "status_cd",
        "tenant_id"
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
        "attempt_no",
        "id",
        "invoice_id",
        "scheduled_for",
        "status_cd",
        "tenant_id"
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
  "notifications": {
    "source": {
      "table_type": null,
      "primary_key": [
        "id"
      ],
      "primary_key_informational": [],
      "unique": [
        [
          "tenant_id",
          "kind_cd",
          "sent_at"
        ]
      ],
      "unique_nulls_equal": [],
      "foreign_keys": [
        [
          [
            "tenant_id"
          ],
          "ow_billing.tenants",
          [
            "id"
          ],
          "no action",
          "no action"
        ]
      ],
      "foreign_keys_informational": [],
      "not_null": [
        "id",
        "kind_cd",
        "sent_at",
        "tenant_id"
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
        "kind_cd",
        "sent_at",
        "tenant_id"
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
  "billing_audit_log": {
    "source": {
      "table_type": null,
      "primary_key": [
        "log_id"
      ],
      "primary_key_informational": [],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "log_id",
        "logged_at"
      ],
      "indexes": [],
      "check_count": 0,
      "checks": [],
      "identity_columns": [],
      "partial": [],
      "expression_unique": [],
      "expression_indexes": [],
      "triggers": {
        "trg_billing_audit_log_id": [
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
        "log_id"
      ],
      "unique": [],
      "unique_nulls_equal": [],
      "foreign_keys": [],
      "foreign_keys_informational": [],
      "not_null": [
        "log_id",
        "logged_at"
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
    "subscriptions": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys"
      ],
      "triggers": [
        "after delete row: source 1, target 0",
        "after update row: source 1, target 0",
        "before update row: source 1, target 0"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "subscriptions_hist": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "usage_events": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 817 rows, 817 distinct keys"
      ],
      "triggers": [
        "before insert row: source 1, target 0"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "rating_periods": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys",
        "source unique ('tenant_id', 'period_start') has no target unique ('tenant_id', 'period_start')"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "rating_results": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys",
        "source FK ('period_id',) -> ow_billing.rating_periods('id',) expected on target as (('period_id',), 'rating_periods', ('id',))",
        "source FK ('subscription_id',) -> ow_billing.subscriptions('id',) expected on target as (('subscription_id',), 'subscriptions', ('id',))"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "invoices": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys",
        "source FK ('period_id',) -> ow_billing.rating_periods('id',) expected on target as (('period_id',), 'rating_periods', ('id',))"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "invoice_lines": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys",
        "source unique ('invoice_id', 'line_no') has no target unique ('invoice_id', 'line_no')",
        "source FK ('invoice_id',) -> ow_billing.invoices('id',) expected on target as (('invoice_id',), 'invoices', ('id',))"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "credit_notes": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 5 rows, 5 distinct keys"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "dunning_attempts": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys",
        "source unique ('invoice_id', 'attempt_no') has no target unique ('invoice_id', 'attempt_no')",
        "source FK ('invoice_id',) -> ow_billing.invoices('id',) expected on target as (('invoice_id',), 'invoices', ('id',))"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "notifications": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys",
        "source unique ('tenant_id', 'kind_cd', 'sent_at') has no target unique ('tenant_id', 'kind_cd', 'sent_at')"
      ],
      "grants": [
        "source grant ow_billing_ro (select) has no target grant for ow_billing_ro",
        "target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart"
      ]
    },
    "billing_audit_log": {
      "constraints": [
        "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys"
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
      "object": "subscriptions",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys"
    },
    {
      "object": "subscriptions_hist",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys"
    },
    {
      "object": "usage_events",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 817 rows, 817 distinct keys"
    },
    {
      "object": "rating_periods",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys"
    },
    {
      "object": "rating_results",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys"
    },
    {
      "object": "invoices",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys"
    },
    {
      "object": "invoice_lines",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys"
    },
    {
      "object": "credit_notes",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 5 rows, 5 distinct keys"
    },
    {
      "object": "dunning_attempts",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys"
    },
    {
      "object": "notifications",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys"
    },
    {
      "object": "billing_audit_log",
      "check": "primary_key_informational_only",
      "detail": "target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys"
    }
  ],
  "dictionary": {
    "source": "live",
    "target": "live"
  }
}
```

## Tier 0 findings (47)
- `subscriptions` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 70 rows, 70 distinct keys
- `subscriptions` trigger_missing: after delete row: source 1, target 0
- `subscriptions` trigger_missing: after update row: source 1, target 0
- `subscriptions` trigger_missing: before update row: source 1, target 0
- `subscriptions` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `subscriptions` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `subscriptions_hist` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys
- `subscriptions_hist` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `subscriptions_hist` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `usage_events` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 817 rows, 817 distinct keys
- `usage_events` trigger_missing: before insert row: source 1, target 0
- `usage_events` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `usage_events` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `rating_periods` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys
- `rating_periods` unique_missing: source unique ('tenant_id', 'period_start') has no target unique ('tenant_id', 'period_start')
- `rating_periods` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `rating_periods` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `rating_results` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 3 rows, 3 distinct keys
- `rating_results` foreign_key_missing: source FK ('period_id',) -> ow_billing.rating_periods('id',) expected on target as (('period_id',), 'rating_periods', ('id',))
- `rating_results` foreign_key_missing: source FK ('subscription_id',) -> ow_billing.subscriptions('id',) expected on target as (('subscription_id',), 'subscriptions', ('id',))
- `rating_results` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `rating_results` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `invoices` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys
- `invoices` foreign_key_missing: source FK ('period_id',) -> ow_billing.rating_periods('id',) expected on target as (('period_id',), 'rating_periods', ('id',))
- `invoices` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `invoices` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `invoice_lines` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 4 rows, 4 distinct keys
- `invoice_lines` unique_missing: source unique ('invoice_id', 'line_no') has no target unique ('invoice_id', 'line_no')
- `invoice_lines` foreign_key_missing: source FK ('invoice_id',) -> ow_billing.invoices('id',) expected on target as (('invoice_id',), 'invoices', ('id',))
- `invoice_lines` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `invoice_lines` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `credit_notes` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 5 rows, 5 distinct keys
- `credit_notes` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `credit_notes` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `dunning_attempts` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys
- `dunning_attempts` unique_missing: source unique ('invoice_id', 'attempt_no') has no target unique ('invoice_id', 'attempt_no')
- `dunning_attempts` foreign_key_missing: source FK ('invoice_id',) -> ow_billing.invoices('id',) expected on target as (('invoice_id',), 'invoices', ('id',))
- `dunning_attempts` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `dunning_attempts` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `notifications` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 1 rows, 1 distinct keys
- `notifications` unique_missing: source unique ('tenant_id', 'kind_cd', 'sent_at') has no target unique ('tenant_id', 'kind_cd', 'sent_at')
- `notifications` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `notifications` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart
- `billing_audit_log` primary_key_informational_only [info]: target PK is informational (Unity Catalog does not enforce it); uniqueness probe passed: 0 rows, 0 distinct keys
- `billing_audit_log` trigger_missing: before insert row: source 1, target 0
- `billing_audit_log` grant_missing: source grant ow_billing_ro (select) has no target grant for ow_billing_ro
- `billing_audit_log` grant_extra: target grant bc8a2ef7-7af5-41c4-a4a4-0bb0d3de444d (modify,select) has no source counterpart

## Tier 1 coverage
```json
{
  "source_counts": {
    "OW_BILLING.SUBSCRIPTIONS": 70,
    "OW_BILLING.SUBSCRIPTIONS_HIST": 0,
    "OW_BILLING.USAGE_EVENTS": 817,
    "OW_BILLING.RATING_PERIODS": 3,
    "OW_BILLING.RATING_RESULTS": 3,
    "OW_BILLING.INVOICES": 4,
    "OW_BILLING.INVOICE_LINES": 4,
    "OW_BILLING.CREDIT_NOTES": 5,
    "OW_BILLING.DUNNING_ATTEMPTS": 1,
    "OW_BILLING.NOTIFICATIONS": 1,
    "OW_BILLING.BILLING_AUDIT_LOG": 0
  }
}
```

## Tier 3 coverage
```json
{
  "subscriptions": {
    "mode": "full_diff",
    "population": 70,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "subscriptions_hist": {
    "mode": "full_diff",
    "population": 0,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "usage_events": {
    "mode": "full_diff",
    "population": 817,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "rating_periods": {
    "mode": "full_diff",
    "population": 3,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "rating_results": {
    "mode": "full_diff",
    "population": 3,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "invoices": {
    "mode": "full_diff",
    "population": 4,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "invoice_lines": {
    "mode": "full_diff",
    "population": 4,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "credit_notes": {
    "mode": "full_diff",
    "population": 5,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "dunning_attempts": {
    "mode": "full_diff",
    "population": 1,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "notifications": {
    "mode": "full_diff",
    "population": 1,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  },
  "billing_audit_log": {
    "mode": "full_diff",
    "population": 0,
    "null_key_rows": {
      "source": 0,
      "target": 0
    },
    "duplicate_source_key_count": 0
  }
}
```
