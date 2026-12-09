run_id: UNT22-14
manifest_sha: dd043a0670be

# Verify report: batch w2-b01 (wave 2, independent verifier)

- Verdict: **PASS**
- Batch: `w2-b01` — units `codes`, `entityAttrValue`, `invoiceHeader`, `customerMaster`, `invoiceLine`
- Graded head verified: `dc03bd1e9c7b7779f2e1087700d3625bf2a352ab` (branch `devin/w2-b01-billing-core`, PR #3663), checked out DETACHED; every re-run's `git_head` stamps exactly this SHA, `git_dirty: false`
- Mapping: `map-draft-2` sha256 `ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a` (byte-identical to the pin)
- Tolerances: `tol-2` sha256 `2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad` (byte-identical to the pin)
- Source: live Oracle `FREEPDB1` per `.migration/connectivity.json`; `source_server` fingerprint `hmac-sha256:70521c21f5967900` recomputed from the run's RO DSN and matching connectivity.json exactly — the real frozen source, never a clone or reseeded copy
- Target: migration cluster `tp_mongodb_20261208T155825Z` (`target_class: migration_cluster`)
- Tier-4 ops: verifier-written `.migration/recon/wave-2/w2-b01/verify-ops.json` (9 ops, >=1 per unit), ops_sha256 `d2d4d3b63667...` — not the batch's ops file (batch ran `eade7a3497a5...`)
- Generated: 2026-12-09, harness runs at the detached graded head

## Re-run results (one live run per unit, seed 0)

| Unit | Verdict | T1 counts | T2 | T3 keyed diffs | T4 parity | Warnings |
|---|---|---|---|---|---|---|
| codes | PASS | 32 | pass (1 field deferred) | full_diff 32/32 | 9/9 ops | none |
| entityAttrValue | PASS | 8337 | pass (6 deferred) | full_diff 8337/8337 | 9/9 ops | none |
| invoiceHeader | PASS | 18750 | pass (8 deferred) | full_diff 18750/18750 | 9/9 ops | none |
| customerMaster | PASS | 25001 | pass (155 deferred) | full_diff 25001/25001 | 9/9 ops | none |
| invoiceLine | PASS | 150000 | pass (19 deferred) | full_diff 150000/150000 | 9/9 ops | none |

Evidence: `.migration/recon/wave-2/w2-b01/<unit>/result.json` (+ `report.md`, `recon.summary.md`) committed on this branch.

## Verifier Tier-4 ops (own, app-level parity)

- `codes_lookup_full_rows`: all 32 lookup rows compared whole-row (codeType/codeVal/codeDesc).
- `cm_status_credit_rollup`: per-status customer counts and credit-limit sums match.
- `cm_exempt_hold_flag_decode`: `yn_to_bool` decode parity on taxExempt/creditHold grouped counts.
- `invhdr_status_totals`: per-status invoice counts and totalAmt sums match.
- `invhdr_invoice_dt_bounds`: min/max invoiceDt agree to the day after `date_string_to_date` conversion.
- `invline_type_amount_rollup`: per-line-type counts, qty and amount sums match (`decimal_round`).
- `invline_glacct_cardinality`: `csv_to_array` element-count distribution of glAcct matches exactly.
- `eav_type_attr_counts`: per-(entityType, attrName) counts match across all 8337 rows.
- `eav_created_dt_bounds`: min/max createdDt agree to the day.

## Probes past the gate

- Duplicate keys: zero duplicate mapping keys on both sides for all five collections (distinct-key count == row count).
- Null/missing parity: per-field null rates match source exactly on every probed field (all spec fields of codes/entityAttrValue/invoiceHeader/invoiceLine; 30 representative fields spanning every conversion type in customerMaster), with the single exception documented under findings.
- Boundary and interior documents: min-key, max-key and two random interior documents per unit compared field-by-field across every spec field (20 documents total, including 150-field customerMaster rows) — zero diffs.
- Empty collections: none; all five roots populated with exactly the source row counts.
- Embed arrays: these five collections declare no embeds, so there is nothing to cardinality-probe; `invoiceLine.glAcct` array-length distribution was probed via Tier 4 instead (matches).
- Spot checks on gate-aggregated fields: covered by the full-diff Tier 3 (every row, not a sample, for all five units) plus the document compares above.

## Outbound references

`units.json` declares `forward_refs: []` for all five units of this batch, so there are no outbound references to validate. No sibling-batch (w2-b02) namespace was probed; wave-1 (`plans`, merged) is the only wave below 2.

## Findings

1. `customerMaster.signupDt` is null in exactly 50 target documents whose source `SIGNUP_DT` is unparseable legacy text (8 distinct garbage shapes: `1/1/1900`, `31-FEB-24`, `29-FEB-23`, `N/A`, `12-13-201`, `00-XXX-00`, `99-999-99`, `'  -   -  '`), matching the committed spec alias `date_string_to_date:dby-90c10b` (`unparseable: null`); the raw strings are preserved in `signupDtRaw` (0 nulls), so no data is lost — behavior as designed, not a defect.
2. `LAST_INVOICE_DT`, `LAST_PAYMENT_DT`, `TERMINATE_DT`, `CONTACT_NOTES` and the `FLAG_*`/`UDF_*` columns are entirely null in the source (25001/25001) and correspondingly null in the target — source data quality, parity holds.
3. The batch's own committed evidence under `.migration/recon/<unit>/` carries `git_head` `a0235aad41f6...` rather than the graded head `dc03bd1e...` (the graded head is the batch's evidence-regeneration commit on top); my re-runs above were taken at the detached graded head itself and stamp `dc03bd1e...`.
4. Atlas M0 TLS handshake flakes (`TLSV1_ALERT_INTERNAL_ERROR`) required whole-run retries on 2 of 5 units before a connection succeeded; no verdict-affecting impact.

## Note

`target_class: migration_cluster` — this IS merge-grade evidence (not a local rehearsal).
