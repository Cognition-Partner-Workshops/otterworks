# Audit countersign — catch-up recon at the freeze watermark (s6.2)

Freeze watermark: **2026-12-09T22:03:16.764859+00:00** (run timestamp of the final
incremental-load delta check; the source is frozen for the run, so current
frozen state is the watermark). Run branch `tp-run/mongodb-20261208T155825Z`
@ `ab24d4de0cd8fe91618a0538c8f7c62eab6521af`, graded git_head `ab24d4de0cd8fe91618a0538c8f7c62eab6521af`.

Scope pins: mapping `map-draft-2` sha256
`ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a`; tolerances `tol-2` sha256
`2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad`; target database
`tp_mongodb_20261208T155825Z` (migration cluster); source `FREEPDB1`
fingerprint `hmac-sha256:70521c21f5967900` matching `.migration/connectivity.json`.
Recon harness 0.3.4, mode `continuous` (Tier 1 counts, Tier 2 aggregates,
sampled Tier 3; Tier 4 app parity not run in continuous mode), seed 0,
each unit scoped with `--collections` to its own collection.

## Final delta-sync check

Verdict **ZERO_DELTA** at 2026-12-09T22:03:16.764859+00:00: 19 watched source tables,
0 delta rows since the parallel run's last cycle
(cycle 4, 2026-12-09T19:26:06Z watermarks), 16/16 target-vs-source count
cross-checks matching. Evidence: `delta_sync.json` in this directory; mechanism
`migration/delta_sync.py` from the s5.1 worker branch (PR #3671), unchanged.

## Per-unit sign-off (final full recon at the watermark)

| Unit | Verdict | Source rows | Target docs | Warnings |
|---|---|---|---|---|
| plans | PASS | 3 | 3 | 0 |
| codes | PASS | 32 | 32 | 0 |
| entityAttrValue | PASS | 8337 | 8337 | 0 |
| invoiceHeader | PASS | 18750 | 18750 | 0 |
| customerMaster | PASS | 25001 | 25001 | 3 |
| invoiceLine | PASS | 150000 | 150000 | 1 |
| billingAuditLog | PASS | 0 | 0 | 0 |
| customerMasterHist | PASS | 0 | 0 | 0 |
| subscriptionsHist | PASS | 0 | 0 | 0 |
| tenants | PASS | 70 | 70 | 0 |
| ratingPeriods | PASS | 3 | 3 | 0 |
| creditNotes | PASS | 5 | 5 | 0 |
| subscriptions | PASS | 70 | 70 | 0 |
| usageEvents | PASS | 817 | 817 | 0 |
| ratingResults | PASS | 3 | 3 | 0 |
| invoices | PASS | 4 | 4 | 0 |

Signed off per unit:

- **plans** — PASS, 3 source rows / 3 target docs, no warnings.
- **codes** — PASS, 32 source rows / 32 target docs, no warnings.
- **entityAttrValue** — PASS, 8337 source rows / 8337 target docs, no warnings.
- **invoiceHeader** — PASS, 18750 source rows / 18750 target docs, no warnings.
- **customerMaster** — PASS, 25001 source rows / 25001 target docs, 3 warning(s): document field customerMaster.relatedAcctIds: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population; document field customerMaster.childAcctIds: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population; document field customerMaster.promoCodes: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population.
- **invoiceLine** — PASS, 150000 source rows / 150000 target docs, 1 warning(s): document field invoiceLine.glAcct: Tier 2 extremes deferred to a sampled Tier 3; not reconciled over the whole population.
- **billingAuditLog** — PASS, 0 source rows / 0 target docs, no warnings.
- **customerMasterHist** — PASS, 0 source rows / 0 target docs, no warnings.
- **subscriptionsHist** — PASS, 0 source rows / 0 target docs, no warnings.
- **tenants** — PASS, 70 source rows / 70 target docs, no warnings.
- **ratingPeriods** — PASS, 3 source rows / 3 target docs, no warnings.
- **creditNotes** — PASS, 5 source rows / 5 target docs, no warnings.
- **subscriptions** — PASS, 70 source rows / 70 target docs, no warnings.
- **usageEvents** — PASS, 817 source rows / 817 target docs, no warnings.
- **ratingResults** — PASS, 3 source rows / 3 target docs, no warnings.
- **invoices** — PASS, 4 source rows / 4 target docs, no warnings.

The 4 warnings (customerMaster x3, invoiceLine x1) are the harness's
structural "Tier 2 extremes deferred to a sampled Tier 3" notice for
array/object fields over the full-diff row threshold — identical text in
every parallel-run cycle (1-4) and not clearable by any worker-side input;
sampled Tier 3 graded clean in all 16 units.

## Runbook skeleton reference

The cutover runbook is authored by the repoint-pack ticket (s6.3-repoint),
never executed by Devin. Its skeleton, per `skills/cutover` step 4:
`.migration/cutover/runbook.md` with sections — (1) exact repoint steps
(connection strings, DNS, config, feature flags), each naming the
customer-held cutover principal as executor; (2) the verification queries
to run immediately after the repoint; (3) the rollback procedure with its
trigger and point of no return; (4) the freeze watermark above as the
catch-up pin the repoint references. This countersign plus the
final-watermark recon evidence are the watermark inputs to that runbook.

No production step was performed; nothing was merged by this worker.

