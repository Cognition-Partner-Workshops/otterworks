run_id: UNT22-11
manifest_sha: dc55a7999bd5

# Verify report: wave 1 batch w1-b01 (unit `plans`)

- **Verdict: PASS**
- Graded head verified: `22c2c9b812dc01ba4477881a351c2c98afa8276c` (branch `devin/w1-b01-plans`, PR #3662); the harness run was executed at a detached checkout of exactly that head (clean tree), so `result.json` grades `git_head` `22c2c9b8…` with `git_dirty` false; the evidence files were then committed onto branch `recon/verify-w1-b01`.
- Mode `live`, target_class `migration_cluster`, target `tp_mongodb_20261208T155825Z.plans`.
- Mapping `map-draft-2` sha256 `ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a` and tolerances `tol-1` sha256 `dfe5fff007b5f89c8185a574594413501e4cbed1a4d5df77bdbcf682282c2f71` — byte-identical to the ticket pins (sha256 of the committed files at the graded head).
- Source identity: `source_db` FREEPDB1, `source_server` hmac-sha256:70521c21f5967900 — matches `.migration/connectivity.json`, i.e. the frozen live Oracle source, not a clone.

## Re-run evidence

One live harness run of unit `plans` with verifier-authored Tier 4 ops
(`.migration/recon/wave-1/w1-b01/plans/ops.verify.json`, committed beside the results; ops_sha256 `656e2e89fe9fde4beb55662a63eba0318ee8088cb829690c52843fb0e73ee979` — not the batch's ops file, whose sha256 `0e3f610d…` matches its recorded evidence):

- `.migration/recon/wave-1/w1-b01/plans/result.json` — verdict PASS, all four tiers green, no warnings.
- Tier 1 counts 3 source rows / 3 target docs; Tier 2 per-field aggregates green; Tier 3 full keyed diff of the whole 3-row population green; Tier 4 two verifier ops green:
  - `verify_plans_full_catalog`: full-catalog row parity incl. the ACTIVE_YN→active flag decoded to a string on both sides (all rows, not only active ones as in the batch's op).
  - `verify_active_plan_fee_stats`: COUNT/SUM/MIN/MAX parity over active plans (fee sum, fee min/max, included-units sum).

## Probes past the gate

- Null/missing rates: 0 nulls in every source column (CODE, TIER_CD, MONTHLY_FEE, INCLUDED_UNITS, OVERAGE_RATE, ACTIVE_YN); 0 missing/null target fields. No boundary/empty cases: collection fully populated, population is 3 documents and was diffed in full.
- Duplicate keys: none on either side; target `_id` set exactly equals the source ID set.
- BSON types per document match the mapping spec's declared bson_type: `_id`/`code` string, `tierCd`/`includedUnits` Int64, `monthlyFee`/`overageRate` Decimal128, `active` bool.
- Spot check of all 3 rows field-by-field (STARTER/GROWTH/SCALE): values identical after canonicalization, e.g. overage_rate 0.055/0.035/0.02 and monthly fees 49/149/499.
- Embeds: none declared for plans; nothing to probe.
- Outbound references: plans declares none (`depends_on`/`forward_refs` empty in `.migration/units.json`); inbound references arrive from wave-3 `subscriptions`, which is not this batch's concern. Nothing to check against sibling batches.

## Findings

None. The re-run reproduced the batch's PASS from independent evidence.

Notes for the record (not findings): the Atlas M0 cluster's intermittent TLS handshake failures required retrying the harness connect, as documented for this engagement; the first verifier ops draft mixed the converting rule `yn_to_bool` with string columns in one op (Tier 4 applies an op's rules to every column) and was corrected before the recorded run — this touched only the verifier's own ops file, never the batch's code or tolerances.
