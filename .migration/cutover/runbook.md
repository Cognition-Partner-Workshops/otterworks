# Cutover runbook — Oracle → MongoDB Atlas production repoint

Run `tp-run/mongodb-20261208T155825Z` · plan step `s6.3-repoint` · board UNT22, ticket UNT22-24.
Prepared 2026-12-09 against run-branch head `ab24d4de`. All times UTC.

**This runbook is never executed by Devin.** Every production step below is executed by the
customer-held cutover principal; Devin never holds or requests the cutover principal
(plugin AGENTS.md rule 5).

- **Cutover shape:** single window (`d-cutover-shape`). One window, one flip, all read surfaces at once.
- **Rollback window:** 24h (`d-rollback-window`) from completion of the flip.
- **Cutover principal and rollback owner:** dhrov.subramanian@cognition.ai — executes every production step and owns the rollback decision.
- **Authorization gate:** nothing in §3 proceeds unless the Plan view decision `d-cutover-authorization` is explicitly selected as `authorize-cutover`. If it shows `hold` or is unselected, halt; do not proceed.
- **Freeze watermark:** **2026-12-09T22:03:16Z** (precisely `2026-12-09T22:03:16.764859+00:00`), evidenced and countersigned in the watermark evidence PR [#3686](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3686).

Scope pins the window verifies against: mapping `map-draft-2` sha256
`ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a`; tolerances `tol-2` sha256
`2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad`; target database
`tp_mongodb_20261208T155825Z` on the Atlas migration cluster; source `FREEPDB1` fingerprint
`hmac-sha256:70521c21f5967900` (must match `.migration/connectivity.json` before any source query runs — fail-closed).

## 1. What the repoint is

The repoint is an environment/configuration flip on the **legacy-billing** service — config, not a
deploy. One key selects the backend; one key carries the target connection string.

| Config key | Pre-cutover value | Post-cutover value |
|---|---|---|
| `BILLING_BACKEND` | `oracle` | `mongodb` |
| `MONGO_LOCAL_URI` | unset / unused under the Oracle backend | the run's Atlas migration-cluster URI, held in the secret store as `MONGODB_ATLAS_URI_SCOPED` — a secret **name**; the value is never written into the repo, artifacts, or logs |
| `ORACLE_HOST` / `ORACLE_PORT` / `ORACLE_SERVICE` / `ORACLE_USER` / `ORACLE_PASSWORD` | frozen source (`FREEPDB1`) | unchanged; read only while `BILLING_BACKEND=oracle` |
| `USAGE_INTERNAL_TOKEN` | unchanged | unchanged (guards internal usage ingest on either backend) |

The target database is fixed in code, not config: `TARGET_DB = "tp_mongodb_20261208T155825Z"`
(`services/legacy-billing/app/backends/mongodb.py`). Both keys are read at request time
(`get_backend()` / `MongoClient(os.environ["MONGO_LOCAL_URI"])`), so the flip takes effect on
process start with the new environment — no code change, no rebuild.

### What the flip changes in this revision (stated, not hidden)

- **All 12 read surfaces** switch to MongoDB: `/api/v1/billing/plans`, `/me`, `/entitlement`,
  `/usage`, `/invoices`, `/invoices/<id>/lines`, `/customer`, `/admin/overdue`, `/admin/dunning`,
  month-end report RPT-114 (`/api/reports/month-end`), reconciliation (`/api/reports/reconciliation`),
  and the storefront reads.
- **Write paths do not move in this window.** The MongoDB backend in this revision implements
  reads only. `POST /api/v1/billing/plan-change` and `POST /internal/usage/events` are Oracle-gated
  (`_oracle_only()`) and answer `501 not available on this backend` under `mongodb`; the storefront
  write actions (plan change, rating finalize, invoice issue, dunning schedule/suspend) have no
  MongoDB write implementation yet. Per the ratified design decisions, the PL/SQL write logic
  (PKG_RATING/INVOICING/DUNNING, trigger validations, scheduler jobs) is reimplemented in the
  application tier **post-cutover**. The source has been frozen/quiescent since the migration
  started, so no production writes are in flight; the write freeze continues through the window
  until that app-tier work lands. Partial cutover is legitimate — hiding it is not.

## 2. Go / no-go criteria (all must be green before step 3.4)

1. `d-cutover-authorization` explicitly selected as `authorize-cutover` in the Plan view.
2. Freeze confirmation clean (step 3.1): source unchanged since the freeze watermark.
3. Final delta check `ZERO_DELTA` (step 3.2) — 0 delta rows, 19/19 watched tables unmoved, 16/16 target-vs-source count cross-checks matching.
4. Watermark recon 16/16 PASS at the exact freeze watermark — already evidenced and countersigned in PR [#3686](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3686); re-run only if step 3.2 applied an increment.
5. Evidence pack complete and reviewed — PR [#3673](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3673) (coverage 16/16, wave reports, parallel-run log, open issues with dispositions, recordings, bill).
6. Rollback owner (dhrov.subramanian@cognition.ai) standing by in the window and has read §5.
7. Atlas migration cluster reachable from the app tier. Known operational noise: the demo M0 cluster intermittently fails TLS handshakes (`TLSV1_ALERT_INTERNAL_ERROR`); connects are retried, and production sizing should be above M0 for the real window.

Any criterion red → **no-go**: the window does not start; nothing is flipped.

## 3. Cutover window — exact ordered steps

Executor of every step: **dhrov.subramanian@cognition.ai** (customer-held cutover principal).
Devin's role is preparation before the window and read-only verification after the flip (§4);
Devin executes nothing in this section.

### 3.1 Freeze confirmation

Confirm the frozen Oracle source still sits at the freeze watermark **2026-12-09T22:03:16Z**
evidenced in PR [#3686](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3686)
(`.migration/recon/continuous/final-watermark/delta_sync.json`, verdict `ZERO_DELTA`).

- Verify the source fingerprint equals `hmac-sha256:70521c21f5967900` (`.migration/connectivity.json`) before any query runs — fail-closed.
- The parallel run proved the source quiescent: watermark pairs (`COUNT(*)`, `MAX(ORA_ROWSCN)` per table) identical across all 4 delta cycles (PR [#3671](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3671)). Freeze confirmation = this pair unchanged since the watermark.

### 3.2 Final delta check

Re-run the incremental-load watermark check against the committed state
(`.migration/sync/state.json` on the delta-sync branch). **Tool location:** `migration/delta_sync.py`
is not committed on the run branch — it lives on the evidence branch `devin/p5-delta-sync`
(PR [#3671](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3671), evidence-only,
unmergeable under the Active ruleset). Fetch/checkout that branch (or copy the `migration/`
tooling from it) into the executor's workspace before the window:

```
python -m migration.delta_sync \
    --cycle final \
    --source-dsn-secret OW_TP_ORACLE_RO_JSON \
    --target-uri-secret MONGODB_ATLAS_URI_SCOPED \
    --target-db tp_mongodb_20261208T155825Z
```

Manual fallback (no tooling needed): per watched source table run
`SELECT COUNT(*), MAX(ORA_ROWSCN) FROM <table>` and compare each pair against the committed
watermark state — any pair that moved is a delta.

Secret names only; values come from the environment and are never printed or persisted.
**Go** only on verdict `ZERO_DELTA`: 0 delta rows, 19/19 tables unmoved, 16/16 count cross-checks
matching. If any watermark moved, that is a **no-go** for this window: apply the final increment
through the run's shared loader (`migration/loader.py`, collection granularity) and re-run the
full continuous recon at the new watermark before any flip.

### 3.3 Final watermark recon (verification, already evidenced)

The full continuous-mode recon at the exact freeze watermark is complete and countersigned:
**16/16 units PASS**, 203,101 source rows reconciled, harness 0.3.4, mode `continuous`
(Tier 1 counts, Tier 2 aggregates, sampled Tier 3), seed 0, evidence under
`.migration/recon/continuous/final-watermark/` on PR
[#3686](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3686) — including the audit
countersign (`audit_countersign.md`). The only warnings (customerMaster ×3, invoiceLine ×1) are
the harness's structural "Tier 2 extremes deferred to a sampled Tier 3" notices, byte-identical in
every parallel-run cycle; sampled Tier 3 graded clean in all 16 units. No re-run is needed unless
step 3.2 applied an increment.

### 3.4 The repoint — the flip

1. Set `BILLING_BACKEND=mongodb` in the legacy-billing service environment.
2. Set `MONGO_LOCAL_URI` to the Atlas migration-cluster URI (secret `MONGODB_ATLAS_URI_SCOPED`).
3. **Recreate the service with the new environment — a plain restart is not enough.**
   In the wired compose estate, `docker-compose.tp.yml` pins `BILLING_BACKEND: oracle` in the
   service's `environment:` block and does not inject `MONGO_LOCAL_URI`; `docker compose restart`
   reuses the existing container's environment and silently keeps Oracle. The flip must edit the
   deployment's env config first — compose: set `BILLING_BACKEND: mongodb` and add `MONGO_LOCAL_URI`
   in the `environment:` block (or an override file), then recreate with the estate's full compose
   invocation, exactly as `make tp-up` runs it (`TP_COMPOSE` in the Makefile):
   `docker compose -f docker-compose.yml -f docker-compose.tp.yml up -d legacy-billing`.
   Both files are required: `docker-compose.tp.yml` carries only overlay fragments (its
   `api-gateway`/`web-app` stanzas have no image/build of their own), so passing it alone makes
   Compose reject the project and the flip never happens. Kubernetes/Helm: update the ConfigMap/Secret
   and `rollout restart`. No rebuild, no image change.
4. Confirm the flip landed: `GET /health` → `{"status": "UP", "service": "legacy-billing", "backend": "mongodb"}`.

### 3.5 Smoke checklist (immediately after the flip)

Run each check; all must pass before declaring the window a success. Tenant ids used must be
pre-existing tenants so no write path is touched.

| # | Check | Expected |
|---|---|---|
| 1 | `GET /health` | `status: UP`, `backend: mongodb` |
| 2 | `GET /api/v1/billing/plans` (with `X-User-ID`) | 200; 3 plans; fee/units/rate fields stringified per the Oracle wire contract |
| 3 | `GET /api/v1/billing/customer` | 200; storefront customer payload from `customerMaster` + `entityAttrValue` |
| 4 | `GET /api/v1/billing/me` and `/entitlement` | 200; entitlement agrees with the plan copy embedded on the subscription |
| 5 | `GET /api/v1/billing/usage` | 200; summary + rated amounts present |
| 6 | `GET /api/v1/billing/invoices` and `/invoices/<id>/lines` | 200; lines served from the invoice document's embedded `lines` array |
| 7 | `GET /api/v1/billing/admin/overdue` and `/admin/dunning` (admin role) | 200; overdue set and dunning attempts (embedded `dunningAttempts`) rendered |
| 8 | `GET /api/reports/month-end` (RPT-114) | 200; month-end rows from `invoiceHeader`/`invoiceLine`/`codes` |
| 9 | `GET /api/reports/reconciliation` | 200; reconciliation `pass` with self-checks (migrated backend contract) |
| 10 | Write surfaces quiescent | `POST /api/v1/billing/plan-change` and `POST /internal/usage/events` answer `501 not available on this backend` — expected in this revision (§1); no write traffic attempted |
| 11 | Systematic parity sweep | `python .migration/parity/run_parity.py --out parity-results.json` (PR [#3672](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3672) mechanism) → 12/12 surfaces PASS against the Oracle backend payloads |
| 12 | Error rate | no 5xx on read surfaces beyond transient Atlas M0 TLS retry noise |

### 3.6 Post-cutover verification (first cycle)

Immediately after the smoke checklist: the first post-cutover continuous recon cycle across all
16 units at the post-flip state (same harness, mode, and scope pins as §3.3). This is read-only
verification Devin runs once the customer has executed the flip — the report lands in the evidence
pack. A non-PASS first cycle is a rollback trigger (§5).

### 3.7 Window close

Declare the window outcome. The **24h rollback window** (`d-rollback-window`) opens at completion
of the flip. Nothing decommissions before the rollback window closes: the Oracle source stays
intact and read-only, the MongoDB target stays as evidence, and Devin's migration credentials are
revoked only after the window closes (drill: ticket UNT22-26).

## 4. Post-cutover (Devin, read-only — after the customer executes)

1. Run the verification queries of §3.5–3.6 and report the result.
2. Rollback drill before the window closes (ticket UNT22-26): exercise §5 as a procedure; record
   what stays read-only, when legacy retires, and when Devin's migration credentials are revoked.

## 5. Rollback procedure

**Rollback is trivial: writes never left Oracle pre-cutover.** Every production write still lands
on Oracle (and the source is frozen, so none are in flight), and nothing written post-cutover
exists only in MongoDB. Rollback is a pure read-path reversal — no data re-sync is needed in
either direction.

- **Trigger:** any post-cutover verification failure (§3.5 smoke, §3.6 first-cycle recon non-PASS),
  or the application error rate breaching the rollback trigger. Decision: the rollback owner,
  dhrov.subramanian@cognition.ai.
- **Steps:**
  1. Reverse the env config edit of §3.4 (compose `environment:` block / ConfigMap back to
     `BILLING_BACKEND=oracle`; `MONGO_LOCAL_URI` may stay — it is unused under `oracle`).
  2. Recreate the service with the restored environment (`up -d` / rollout restart — same
     recreate-not-restart rule as §3.4).
  3. Verify rollback against **Oracle expectations** (not the §3.5 MongoDB checklist):
     `GET /health` → `backend: oracle`; the 12 parity surfaces serve Oracle data; reconciliation
     returns `baseline` — the legacy estate carries no self-checks, so `baseline` (not `pass`)
     is the healthy Oracle contract; smoke item 10 no longer applies (write endpoints are
     available again under the Oracle backend).
  4. Stand down the window. The MongoDB target stays read-only evidence; decommissioning and
     credential revocation happen only after the rollback window closes.
- **Point of no return:** none before decommission. The first irreversible step is retiring the
  Oracle source, which nothing in this run does.

## 6. Evidence references

- **Evidence pack:** PR [#3673](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3673) (branch `devin/p6-evidence-pack`) — coverage 16/16, wave reports, parallel-run log, open issues, rollback steps, bill.
- **Watermark evidence (freeze pin):** PR [#3686](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3686) (branch `devin/p6-catchup-recon`) — final delta check `ZERO_DELTA`, 16/16 continuous PASS at watermark **2026-12-09T22:03:16Z**, audit countersign.
- **Parallel-run evidence:** PR [#3671](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3671) (delta sync, branch `devin/p5-delta-sync`) and PR [#3672](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3672) (continuous recon + app parity, branch `devin/p5-parity-queries`) — 3/3 green cycles, 12/12 surfaces PASS, zero-delta streak 4, zero drift.
- **Wave merge evidence:** PRs [#3662](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3662) (w1-b01), [#3663](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3663) (w2-b01), [#3668](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3668) (w2-b02), [#3669](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3669) (w3-b01), [#3670](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3670) (w4-b01); verifier branches `recon/verify-<batch>`.
- **Recordings** (chaptered viewer links, per the evidence pack §4):
  - [Wave 1 — plans canary from Atlas](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=f5bba6d3-df9f-4736-b820-4afd380dcd86)
  - [Wave 2 — billing-core read paths from Atlas](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=9d9c9dfb-9773-4a90-ba2d-9cbe918c4c4c)
  - [Wave 3 — subscriptions/usage/rating-periods/credit-notes from Atlas](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=92900c01-9c34-41e7-ad4b-993035347dba)
  - [Wave 4 — rating-results/invoices from Atlas](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=597413bb-fbe7-4d33-b514-866464a9d202)
  - [Final walkthrough — full app on MongoDB Atlas, Oracle disconnected](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=9e5a4ef3-d583-49ea-a748-1496b1e0a401)

## 7. Open issues carried into the window (from the evidence pack §5)

1. **pkg_* grant gap:** `/plans`, `/me`, `/entitlement`, `/invoices/<id>/lines`, `/admin/overdue`
   parity rests on the fixture-verified basis (RO principal lacks EXECUTE on the OW_BILLING
   packages); `/usage` is amber. Full procedure parity against production Oracle awaits the
   customer granting execution or accepting the fixture basis — a call for the cutover principal.
2. **`histDt` fixture caveat:** zero-row hist/audit collections, `accepted_empty` under tol-2; cannot affect merge evidence.
3. **Atlas M0 TLS flakes:** retry connects; size production above M0 for the real window.
