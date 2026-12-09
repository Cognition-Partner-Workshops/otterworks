run_id: UNT22-15
manifest_sha: dd043a0670be

# Verify report: batch w2-b02 (wave 2, independent verifier)

- Verdict: **PASS** (graded from the evidence below by the manager; not self-certified)
- Units: billingAuditLog, customerMasterHist, subscriptionsHist, tenants
- Graded head verified: `593862e990d6ef4e4954bd23406081e8e6b70e6c` (checked out DETACHED; every re-run's `git_head` stamps it, `git_dirty: false`)
- Mapping `map-draft-2` sha256 `ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a`; tolerances `tol-2` sha256 `2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad` — byte-identical to the ticket pins, confirmed with sha256sum before running
- Mode `live`, target_class `migration_cluster`, target db `tp_mongodb_20261208T155825Z`; source `FREEPDB1` fingerprint `hmac-sha256:70521c21f5967900` matches `.migration/connectivity.json` — the real frozen EC2 source, never a clone or reseeded copy
- Tier-4 ops are my own (`.migration/recon/wave-2/w2-b02/ops/<unit>.json`); `ops_sha256` differs from the batch's in every re-run. The zero-row units use tenant-anchored geometries (`$unionWith(tenants)` + `$group` vs `FULL OUTER JOIN` per-tenant aggregates, or dual-anchored scalar totals for billingAuditLog, which has no tenant key) so every op emits rows on both sides.

## Re-run results (one live run per unit, seed 0)

| Unit | Verdict | Tiers 1-4 | Tier-4 checks | Warnings |
|---|---|---|---|---|
| tenants | PASS | all pass | 2 (tenant_status_exemption_rollup, notification_kind_fanout) | none |
| subscriptionsHist | PASS | all pass | 1 (subscription_history_closure_per_tenant) | none |
| customerMasterHist | PASS | all pass | 1 (customer_history_sequenced_per_tenant) | none |
| billingAuditLog | PASS | all pass | 1 (audit_log_message_saturation_totals) | none |

Evidence: `result.json` / `report.md` / `recon.summary.md` per unit beside this report. One misconfigured first attempt at tenants (missing `--collections`, graded the whole spec) was deleted and is not evidence; the graded run is the scoped re-run.

## Probes past the gate (direct reads both sides, 2026-12-09)

- tenants: 70 rows source = 70 docs target; `_id` distinct both sides; boundary docs identical (`00000000-0000-0000-0000-000000000001` .. `fd52ea22-b475-5783-4a84-900e36eb5289`); missing/null rate 0/70 for name, taxExempt, statusCd, notifications.
- `taxExempt` decode: source `Y`=6/`N`=64 vs target `true`=6/`false`=64, all BSON bool — `yn_to_bool` conversion correct.
- `statusCd` distribution identical both sides: `{10: 69, 20: 1}`.
- notifications embed: source 1 child row on 1 tenant (kind_cd 2); target array-length distribution `{0: 69, 1: 1}` with kindCd 2 on the single carrying tenant — cardinality and content match.
- subscriptionsHist, customerMasterHist, billingAuditLog: zero rows in the frozen source and zero docs in the target (empty-collection probe), consistent with tol-2 `accepted_empty`; Tier-4 ops still emitted 70-row (per-tenant) and 1-row (scalar totals) parity sets respectively.

## Outbound references (checked against merged waves only — wave 1 `plans` on the run branch)

- All four units declare `depends_on: []` / `forward_refs: []` in units.json; tenants has no outbound reference fields.
- subscriptionsHist (`planId`) and customerMasterHist (`custId`) are zero-row: no reference values exist to resolve, so no sibling-batch namespace was probed. `plans` (wave 1, merged) holds 3 docs in the target, so the merged-wave reference target exists.

## Findings

None.
