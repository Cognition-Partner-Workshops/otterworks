# Cutover evidence pack — Oracle → MongoDB Atlas run `tp-run/mongodb-20261208T155825Z`

Plan step `s6.1-evidence-pack` (board UNT22, ticket UNT22-22). Compiled 2026-12-09 against run-branch head `ab24d4de` (waves 1–4 merged). All times UTC.

**Cutover shape:** single window (`d-cutover-shape`). The repoint is **never executed by Devin** — cutover principal and rollback owner: **dhrov.subramanian@cognition.ai** (customer-held, plugin AGENTS.md rule 5). **The run stops at `d-cutover-authorization`**: no repoint step proceeds without the customer's explicit authorization of that named decision in the Plan view.

**Headline video proof:** [final walkthrough — full app serving every migrated read path from MongoDB Atlas with Oracle disconnected](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=9e5a4ef3-d583-49ea-a748-1496b1e0a401). Per-wave recordings in §4 Recordings.

## 1. Coverage

All **16 collections** of the approved mapping spec are migrated and evidenced. Spec pins, byte-verified at run-branch head with `sha256sum`:

- Mapping spec `map-draft-2`, sha256 `ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a` (`.migration/mapping_spec.json`, 16 collection entries)
- Tolerances `tol-2`, sha256 `2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad` (`.migration/recon_tolerances.json`; `accepted_empty`: FIXTURE_META, billingAuditLog, customerMasterHist, subscriptionsHist)

Per-unit mapping reference = the collection's entry in `.migration/mapping_spec.json` (`collections[i]`); unit-to-wave assignment in `.migration/units.json`. Live target counts were re-read from the Atlas migration cluster (`tp_mongodb_20261208T155825Z`) on 2026-12-09 while compiling this pack and match the recon evidence; the three zero-row collections are zero-row by design (`accepted_empty`).

| Collection | Source table(s) | Wave/batch | Merge evidence | Live target count | Batch recon | Verifier recon |
|---|---|---|---|---|---|---|
| plans | PLANS | w1-b01 | PR #3662 | 3 | PASS (4 tiers, 0 warnings) | PASS |
| codes | CODES | w2-b01 | PR #3663 | 32 | PASS | PASS |
| entityAttrValue | ENTITY_ATTR_VALUE | w2-b01 | PR #3663 | 8,337 | PASS | PASS |
| invoiceHeader | INVOICE_HEADER | w2-b01 | PR #3663 | 18,750 | PASS | PASS |
| customerMaster | CUSTOMER_MASTER | w2-b01 | PR #3663 | 25,001 | PASS | PASS |
| invoiceLine | INVOICE_LINE | w2-b01 | PR #3663 | 150,000 | PASS | PASS |
| tenants | TENANTS, NOTIFICATIONS (embed) | w2-b02 | PR #3668 | 70 | PASS | PASS |
| billingAuditLog | BILLING_AUDIT_LOG | w2-b02 | PR #3668 | 0 (accepted_empty) | PASS | PASS |
| customerMasterHist | CUSTOMER_MASTER_HIST | w2-b02 | PR #3668 | 0 (accepted_empty) | PASS | PASS |
| subscriptionsHist | SUBSCRIPTIONS_HIST | w2-b02 | PR #3668 | 0 (accepted_empty) | PASS | PASS |
| subscriptions | SUBSCRIPTIONS | w3-b01 | PR #3669 | 70 | PASS | PASS |
| usageEvents | USAGE_EVENTS | w3-b01 | PR #3669 | 817 | PASS | PASS |
| ratingPeriods | RATING_PERIODS | w3-b01 | PR #3669 | 3 | PASS | PASS |
| creditNotes | CREDIT_NOTES | w3-b01 | PR #3669 | 5 | PASS | PASS |
| ratingResults | RATING_RESULTS | w4-b01 | PR #3670 | 3 | PASS | PASS |
| invoices | INVOICES, INVOICE_LINES, DUNNING_ATTEMPTS (embeds) | w4-b01 | PR #3670 | 4 | PASS | PASS |

## 2. Wave reports

Every wave merged on the strength of the recon harness verdict alone (plugin AGENTS.md rule 4): batch evidence graded live (`mode: live`, `target_class: migration_cluster`, source `FREEPDB1` fingerprint `hmac-sha256:70521c21f5967900` matching `.migration/connectivity.json`), then independently re-run by a verifier session at the exact graded head checked out detached, with verifier-written Tier-4 ops (`ops_sha256` distinct from the batch's in every re-run). Verifier evidence and reports live on the `recon/verify-<batch>` branches under `.migration/recon/wave-<n>/<batch>/`.

### Wave 1 — batch w1-b01 (plans, canary)

- **PR:** [#3662](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3662) — owner-merged (merge commit `1b1b2102`, 2026-12-09 03:03).
- **Graded head verified:** `22c2c9b812dc01ba4477881a351c2c98afa8276c` (branch `devin/w1-b01-plans`).
- **Batch recon:** PASS, tiers 1–4, 0 warnings. Tolerances `tol-1` sha256 `dfe5fff0…` — wave 1 predates the tol-2 amendment (`accepted_empty`); plans holds no accepted-empty collection, so the pin difference is immaterial to its evidence.
- **Verifier:** PASS — branch `recon/verify-w1-b01`, report `.migration/recon/wave-1/w1-b01/verify-report.md` (run_id UNT22-11, manifest_sha `dc55a7999bd5`). Full-catalog Tier-4 ops incl. ACTIVE_YN decode parity; zero findings. Re-run at detached graded head, `git_dirty: false`.

### Wave 2 — batch w2-b01 (codes, entityAttrValue, invoiceHeader, customerMaster, invoiceLine)

- **PR:** [#3663](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3663) — squash-merged `223670db`, 2026-12-09 16:20.
- **Graded head verified:** `dc03bd1e9c7b7779f2e1087700d3625bf2a352ab` (branch `devin/w2-b01-billing-core`).
- **Batch recon:** PASS ×5 units, tiers 1–4, 0 warnings, tol-2.
- **Verifier:** PASS — branch `recon/verify-w2-b01`, report `.migration/recon/wave-2/w2-b01/verify-report.md` (run_id UNT22-14, manifest_sha `dd043a0670be`). Tier 1 counts 32 / 8,337 / 18,750 / 25,001 / 150,000; Tier 3 full keyed diffs of the whole populations green; 9 verifier Tier-4 ops green per unit; zero findings.

### Wave 2 — batch w2-b02 (tenants, billingAuditLog, customerMasterHist, subscriptionsHist)

- **PR:** [#3668](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3668) — squash-merged `f2ef5b1e`, 2026-12-09 16:27.
- **Graded head verified:** `593862e990d6ef4e4954bd23406081e8e6b70e6c`.
- **Batch recon:** PASS ×4 units, tiers 1–4, 0 warnings, tol-2. Zero-row hist/audit units covered by tenant-anchored Tier-4 geometries (`$unionWith` / `FULL OUTER JOIN`) so rows exist on both sides.
- **Verifier:** PASS — branch `recon/verify-w2-b02`, report `.migration/recon/wave-2/w2-b02/verify-report.md` (run_id UNT22-15, manifest_sha `dd043a0670be`). tenants 70/70 with embed cardinality match; hist/audit empty-collection probes consistent with `accepted_empty`; zero findings.

### Wave 3 — batch w3-b01 (subscriptions, usageEvents, ratingPeriods, creditNotes)

- **PR:** [#3669](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3669) — squash-merged `ea2fae47`, 2026-12-09 18:41.
- **Graded head verified:** `b16bb514f8568cf997b4f19f734c805bb3be8e37` (post-review head; evidence re-run after the review fix moved the head).
- **Batch recon:** PASS ×4 units, tiers 1–4, 0 warnings, tol-2.
- **Verifier:** PASS — branch `recon/verify-w3-b01`, report `.migration/recon/wave-3/w3-b01/verify-report.md` (run_id UNT22-17, manifest_sha `0fa49c8fd101`). 9 verifier Tier-4 checks across the 4 units; probe results in `.migration/recon/wave-3/w3-b01/probe-results.json`; zero findings.

### Wave 4 — batch w4-b01 (ratingResults, invoices)

- **PR:** [#3670](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3670) — squash-merged `ab24d4de`, 2026-12-09 19:15.
- **Graded head verified:** `036261e90539454037eeece9c4d2f5e459051847` (post-review head incl. the suspension-proration multiply-before-divide fix; evidence re-run at that head).
- **Batch recon:** PASS ×2 units, tiers 1–4, 0 warnings, tol-2. Embed arrays (`lines`, `dunningAttempts`) verified: length distributions match Oracle child-row counts exactly.
- **Verifier:** PASS — branch `recon/verify-w4-b01`, report `.migration/recon/wave-4/w4-b01/verify-report.md` (run_id UNT22-19, manifest_sha `1a21dbcb1439`). Outbound references resolved against merged lower-wave collections with zero missing; zero findings.

## 3. Parallel-run log (phase p5)

Window 2026-12-09, against the frozen source. Two evidence PRs, both **open** and evidence-only:

- [#3671](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3671) — delta sync (branch `devin/p5-delta-sync`): incremental-load mechanism (`migration/delta_sync.py`, `COUNT(*)` + `MAX(ORA_ROWSCN)` watermark pair per source table) + cycle evidence.
- [#3672](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3672) — continuous recon + app-level parity (branch `devin/p5-parity-queries`): parity runner (`.migration/parity/run_parity.py`) + per-cycle artifacts under `.migration/recon/continuous/cycle-N/`.

**Neither PR is mergeable under the Active ruleset** (`Mongo_verify`, enforcement `active` on `refs/heads/tp-run/mongodb-20261208T155825Z`): it requires the `mongo-recon/verify` status check, which only wave-verifier sessions post; the evidence PRs carry no such status. They merge — if at all — only by manager/owner action outside the verifier gate.

Results:

- **Continuous recon: 16/16 PASS per cycle, 3/3 cycles green** (cycle-1 19:50, cycle-2 20:01, cycle-3 20:10 commits on `devin/p5-parity-queries`). Mode `continuous` (Tier 1+2+sampled Tier 3), map-draft-2 / tol-2, source fingerprint match per unit.
- **App-level parity: 12/12 surfaces PASS per cycle** — `/plans`, `/customer`, `/customer` attrs, month-end RPT-114, reconciliation, `/me`, `/entitlement`, `/usage`, `/invoices`, `/invoices/<id>/lines`, `/admin/overdue`, `/admin/dunning`.
- **Delta sync: 4/4 cycles ZERO_DELTA** — zero-delta streak **4** (cycle-4 re-run on the review-hardened mechanism), 0 delta rows, 0/16 collection count mismatches per cycle, 19 source tables / 203,101 rows, watermarks identical across cycles.
- **Zero red runs, zero drift entries, zero fix tickets** — drift reports at `.migration/recon/continuous/drift_report.md` on both evidence branches.
- Green streak of 3 consecutive fully-green cycles met → evidence for gate `g-parallel-run-clean` (manager owns the gate).

Constant documented deviations (not drift): fixture-oracle stand-in for pkg_* surfaces (see §5.1); `/usage` method deviation (§5.1); timestamp normalization to millisecond precision both sides (BSON ms-only vs Oracle TIMESTAMP µs — accepted as the migrated platform's fixed precision; recon passes under tol-2); volatile fields `generated_at` and `meta.source.engine` excluded by design on report surfaces, with reconciliation comparing balances exactly.

## 4. Recordings

End-to-end screen recordings, all captured on the wave-1 session [`42e5f6a852b1401fb510d78f1464a579`](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579) (which doubles as the testing/recording agent). Each opens in the chaptered viewer.

- [Wave 1](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=f5bba6d3-df9f-4736-b820-4afd380dcd86) — the plans canary read path serving from Atlas with parity green. Caveats: canary scale (3 rows); graded under tol-1 (pre-amendment), immaterial since plans holds no accepted-empty collection.
- [Wave 2](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=9d9c9dfb-9773-4a90-ba2d-9cbe918c4c4c) — billing-core read paths (codes, entityAttrValue, invoiceHeader, customerMaster, invoiceLine; then tenants + hist/audit) serving from Atlas, including the dirty `signupDt` quarantine behavior. Caveats: hist/audit collections are zero-row by design (`accepted_empty`); pkg-derived surfaces are fixture-verified per §5.1.
- [Wave 3](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=92900c01-9c34-41e7-ad4b-993035347dba) — subscriptions/usageEvents/ratingPeriods/creditNotes read paths serving from Atlas. Caveat: the `/usage` method deviation of §5.1 applies to its parity basis.
- [Wave 4](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=597413bb-fbe7-4d33-b514-866464a9d202) — ratingResults/invoices read paths serving from Atlas with embedded `lines`/`dunningAttempts` arrays intact. Caveat: invoice population is fixture-scale (4 invoices) in the frozen source.
- [Final walkthrough — Oracle disconnected](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579?testRecording=9e5a4ef3-d583-49ea-a748-1496b1e0a401) — headline proof: the full application serving every migrated read path from MongoDB Atlas with the Oracle source disconnected. Caveats: pkg-derived surfaces rest on the fixture-verified basis of §5.1; the target is a demo-scale M0 cluster, not production sizing.

## 5. Open issues

1. **pkg_* grant gap (fixture-verified surfaces).** The frozen source's read-only principal cannot execute `pkg_plans`/`pkg_rating`/`pkg_invoicing`/`pkg_dunning` (PLS-00904). Per the wave-2/3 precedent, pkg-dependent parity surfaces use the fixture oracle for the oracle side: **`/plans`, `/me`, `/entitlement`, `/invoices/<id>/lines`, `/admin/overdue`** — with the statically seeded tables those packages read verified byte-identical between fixture and frozen source at fixture assembly. **`/usage` is amber**: fixture `usage_events` differ from the frozen source for the static tenants, so a direct fixture stand-in is invalid; parity there is byte comparison oracle-backend(fixture) vs mongodb-backend(rehearsal) on identical fixture data **plus** an availability/shape check of the Atlas endpoint on production data. Full procedure parity against production Oracle remains unproven until the customer grants execution (or accepts the fixture basis) — a call for the cutover principal, not a merge blocker under the ratified precedent.
2. **`histDt` fixture caveat (Tier-3 quarantine).** Fixture-mode `histDt` evidence for `subscriptionsHist`/`customerMasterHist` is UNVERIFIED: trigger-written `DD-MON-YY HH24:MI:SS` vs pinned `%d-%b-%y` format mismatch quarantined to null (`date_string_to_date!unconverted` on all fixture rows), ratified by the wave manager and documented in [PR #3668's body](https://github.com/Cognition-Partner-Workshops/otterworks/pull/3668). It cannot affect merge evidence: both tables are zero-row in the frozen live source, `accepted_empty` under tol-2, never graded.
3. **Atlas M0 TLS handshake flakes.** The demo M0 cluster intermittently fails TLS handshakes (`TLSV1_ALERT_INTERNAL_ERROR`, roughly a third to a half of connects, TLS-version-independent). Behavior is defined and observed: the loader retries connects (5×); the recon harness does **not** retry, so an affected unit run is retried whole with identical inputs — safe per the harness skill because a pre-grading connect failure produces no verdict, so the retry is not a second live run. Parallel-run retries: cycle-1 five units, cycle-2 zero, cycle-3 three; parity runner retries estate-unavailable 503s. w4 `ratingResults` needed one whole-run retry. No data impact; operational noise only — but production-grade clusters should be sized above M0 for the real window.

## 6. Rollback steps

Write paths never left Oracle pre-cutover: every production write still lands on Oracle, and the frozen source is unchanged (delta sync proved watermarks identical across all cycles). Rollback is therefore a pure read-path reversal, executable by the rollback owner (dhrov.subramanian@cognition.ai) without Devin:

1. **Trigger** (named in the runbook, ticket UNT22-24/s6.3): any post-cutover verification failure, first-cycle recon non-PASS, or application error rate breaching the rollback trigger.
2. **Reverse the read-path env flip** — repoint the legacy-billing read configuration back to the Oracle backend (the exact env/config keys and values are enumerated in the repoint runbook; the flip is config, not a deploy).
3. **Continue on Oracle reads** — no data re-sync is needed in either direction: Oracle never stopped being the write system of record, and nothing written post-cutover exists only in MongoDB.
4. **Verify rollback** — re-run the cutover verification queries against the Oracle-backed service; confirm the 12 parity surfaces serve Oracle data.
5. **Stand down the window** — MongoDB target stays read-only evidence; decommissioning and Devin credential revocation happen only after the rollback window closes (ticket UNT22-26 drill).

Point of no return: none before decommission; the first irreversible step is retiring the Oracle source, which nothing in this run does.

## 7. Bill

ACU and wall-time figures read from the board sessions by the manager, 2026-12-09. Wall times are session active spans; gaps between a ticket's creation and its session settling reflect inactivity suspensions, not continuous work. Session links: `https://partner-workshops.devinenterprise.com/sessions/<id>`.

### Per phase

| Phase | Tickets | ACU |
|---|---|---|
| p1 setup | UNT22-1 | 7.08 |
| p2 inventory (pipeline, access review, dependency register, fixture, co-writes) | UNT22-3, -4, -5, -6, -7 | 94.46 |
| p3 model (design decisions, unit derivation) | UNT22-8, -9 | 26.01 |
| p4 waves 1–4 (migrate + verify) | UNT22-10 .. -19 | 258.27 |
| p5 parallel run (delta sync + parity) | UNT22-20, -21 | 35.50 |
| p6 cutover (evidence pack, catch-up recon, repoint pack; post-verify/drill never run — see per-ticket) | UNT22-22 .. -26 | 25.22 |
| **Manager session** (orchestration, grading, wave closes; snapshot as of 2026-12-09 22:12) | — | 118.52 |
| **Run total** | | **565.06** |

Worker subtotal through p5: **421.32 ACU**.

### Per ticket

**p1 setup**

| Ticket | Step | Session | ACU | Wall (UTC) |
|---|---|---|---|---|
| UNT22-1 | s1.1-blueprint | [838597955eb74c1a9ed5324d8b12d7f8](https://partner-workshops.devinenterprise.com/sessions/838597955eb74c1a9ed5324d8b12d7f8) | 7.08 | 2026-12-08 15:59 → 16:04 |

**p2 inventory**

| Ticket | Step | Session | ACU | Wall (UTC) |
|---|---|---|---|---|
| UNT22-3 | s2.1 modeling pipeline | [610bf35eb92c4478976b4618cca8e341](https://partner-workshops.devinenterprise.com/sessions/610bf35eb92c4478976b4618cca8e341) | 34.51 | 2026-12-08 16:06 → ~17:00 |
| UNT22-4 | s2.2 access review | [373cb80689134b08a79bd1e1ffdff586](https://partner-workshops.devinenterprise.com/sessions/373cb80689134b08a79bd1e1ffdff586) | 15.37 | 16:15 → 17:52 |
| UNT22-5 | s2.3 dependency register | [f8221749149243f4bb9ce1c64dc2a7cc](https://partner-workshops.devinenterprise.com/sessions/f8221749149243f4bb9ce1c64dc2a7cc) | 7.83 | 17:43 → 17:49 |
| UNT22-6 | s2.5 co-writes observe | [5f3e36b8d3804ba384733f5286e5d2b8](https://partner-workshops.devinenterprise.com/sessions/5f3e36b8d3804ba384733f5286e5d2b8) | 6.73 | 17:24 → 17:43 |
| UNT22-7 | s2.4 fixture | [a13f599e13414dfdb2d047b5462e1da8](https://partner-workshops.devinenterprise.com/sessions/a13f599e13414dfdb2d047b5462e1da8) | 30.02 | 16:22 → ~19:00 |
| | **p2 subtotal** | | **94.46** | |

**p3 model**

| Ticket | Step | Session | ACU | Wall (UTC) |
|---|---|---|---|---|
| UNT22-8 | s3.1 design decisions | [251bee771826494b979ffb12e303e9d4](https://partner-workshops.devinenterprise.com/sessions/251bee771826494b979ffb12e303e9d4) | 10.66 | 17:52 → 18:24 |
| UNT22-9 | s3.3 unit derivation | [1d06977cbd224c6f925a1a8be108a8bc](https://partner-workshops.devinenterprise.com/sessions/1d06977cbd224c6f925a1a8be108a8bc) | 15.35 | 18:24 → 18:58 |
| | **p3 subtotal** | | **26.01** | |

**p4 waves** (migrate + verify per batch)

| Ticket | Step | Session | ACU | Wall (UTC) |
|---|---|---|---|---|
| UNT22-10 | s4.1.b01 migrate w1-b01 (+ recordings) | [42e5f6a852b1401fb510d78f1464a579](https://partner-workshops.devinenterprise.com/sessions/42e5f6a852b1401fb510d78f1464a579) | 114.48 | 2026-12-08 19:31 → ongoing (recording duties; this session doubles as the testing/recording agent) |
| UNT22-11 | s4.1.verify.b01 | [2b04820bdc6e4f1f8341cdb5b4a4ed5b](https://partner-workshops.devinenterprise.com/sessions/2b04820bdc6e4f1f8341cdb5b4a4ed5b) | 7.09 | 21:54 → 22:02 |
| | **wave 1 subtotal** | | **121.57** | |
| UNT22-12 | s4.2.b01 migrate w2-b01 | [b59dffcd57414d55b96a97ab17bfaf29](https://partner-workshops.devinenterprise.com/sessions/b59dffcd57414d55b96a97ab17bfaf29) | 33.78 | 2026-12-09 03:04 → 16:20 |
| UNT22-13 | s4.2.b02 migrate w2-b02 | [8b2c08fe002c4e4387124fdc1ec2d7ef](https://partner-workshops.devinenterprise.com/sessions/8b2c08fe002c4e4387124fdc1ec2d7ef) | 26.64 | 03:04 → 16:27 |
| UNT22-14 | s4.2.verify.b01 | [780e07216768425eb602ecee5a507948](https://partner-workshops.devinenterprise.com/sessions/780e07216768425eb602ecee5a507948) | 12.36 | 16:09 → 16:25 |
| UNT22-15 | s4.2.verify.b02 | [49de84a7aa2b4eefbd7157c6120a2b22](https://partner-workshops.devinenterprise.com/sessions/49de84a7aa2b4eefbd7157c6120a2b22) | 7.82 | 16:23 → 16:32 |
| | **wave 2 subtotal** | | **80.60** | |
| UNT22-16 | s4.3.b01 migrate w3-b01 | [2ca2839f4af747d59243aafa8a097d0d](https://partner-workshops.devinenterprise.com/sessions/2ca2839f4af747d59243aafa8a097d0d) | 23.32 | 17:25 → 18:45 |
| UNT22-17 | s4.3.verify.b01 | [71a99fc39a99490e83ef92ae851f450d](https://partner-workshops.devinenterprise.com/sessions/71a99fc39a99490e83ef92ae851f450d) | 1.96 | 18:26 → 18:44 |
| | **wave 3 subtotal** | | **25.28** | |
| UNT22-18 | s4.4.b01 migrate w4-b01 | [404e420a1b8443cd93e8e36ae3603295](https://partner-workshops.devinenterprise.com/sessions/404e420a1b8443cd93e8e36ae3603295) | 28.77 | 18:44 → 19:03 |
| UNT22-19 | s4.4.verify.b01 | [4f4d02fb40294a7f88bcd9076f2adf52](https://partner-workshops.devinenterprise.com/sessions/4f4d02fb40294a7f88bcd9076f2adf52) | 2.05 | 19:05 → 19:15 |
| | **wave 4 subtotal** | | **30.82** | |
| | **p4 subtotal** | | **258.27** | |

**p5 parallel run**

| Ticket | Step | Session | ACU | Wall (UTC) |
|---|---|---|---|---|
| UNT22-20 | s5.1 delta sync | [bdb653e5e699495e95dfa1ca51d056e6](https://partner-workshops.devinenterprise.com/sessions/bdb653e5e699495e95dfa1ca51d056e6) | 10.11 | 19:15 → 19:38 |
| UNT22-21 | s5.2 parity queries | [4561498cf9d14fa48e5196a7f17d2de6](https://partner-workshops.devinenterprise.com/sessions/4561498cf9d14fa48e5196a7f17d2de6) | 25.39 | 19:15 → 20:11 |
| | **p5 subtotal** | | **35.50** | |

**p6 cutover**

| Ticket | Step | Session | ACU | Wall (UTC) |
|---|---|---|---|---|
| UNT22-22 | s6.1 evidence pack (this pack) | [a8e3ea198252400a99efbaa3fdfc1c6c](https://partner-workshops.devinenterprise.com/sessions/a8e3ea198252400a99efbaa3fdfc1c6c) | 9.95 | 2026-12-09 20:11 → 21:32 |
| UNT22-23 | s6.2 catch-up recon | [c4fc1069716a44008ffd282b77864692](https://partner-workshops.devinenterprise.com/sessions/c4fc1069716a44008ffd282b77864692) | 5.66 | 22:02 → 22:10 |
| UNT22-24 | s6.3 repoint pack (never executed) | [4de4b6dad1a24752be310fd6507e8aee](https://partner-workshops.devinenterprise.com/sessions/4de4b6dad1a24752be310fd6507e8aee) | 9.61 | 22:10 → 22:17 |
| UNT22-25, -26 | s6.4 post-cutover verify, s6.5 rollback drill | never run in this scope — post-cutover, blocked by design: the owner executes any repoint | 0.00 | — |
| | **p6 subtotal** | | **25.22** | |
| **Manager session** | orchestration / grading / wave closes | [605ac823d41b40a4811398b18606650a](https://partner-workshops.devinenterprise.com/sessions/605ac823d41b40a4811398b18606650a) | 118.52 (snapshot as of 2026-12-09 22:12) | active since 2026-12-08 15:57 |
| | **Run total** | | **565.06** | |

Per the cutover skill, the cutover tickets' rows and the run total land here when the last cutover ticket closes, after post-cutover verification — never earlier.
