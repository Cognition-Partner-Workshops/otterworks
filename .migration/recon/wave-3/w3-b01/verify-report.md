run_id: UNT22-17
manifest_sha: 0fa49c8fd101

# Verify report: wave 3 batch w3-b01

Verifier result recorded for manager grading: PASS. This report is evidence input only; it is not a merge assertion.

## Scope and pins

- Batch: `w3-b01`
- Units: `ratingPeriods`, `creditNotes`, `subscriptions`, `usageEvents`
- Verified head: `b16bb514f8568cf997b4f19f734c805bb3be8e37`, checked out detached before the live harness runs
- Mapping: `map-draft-2`, sha256 `ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a`
- Tolerances: `tol-2`, sha256 `2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad`
- Source: live Oracle service `FREEPDB1`; recorded source fingerprint `hmac-sha256:70521c21f5967900`, matching `.migration/connectivity.json`
- Target: migration cluster database `tp_mongodb_20261208T155825Z`; verifier wrote nothing to it

## Independent live recon evidence

Each run was scoped with `--collections` to its unit, used verifier-written Tier-4 ops under `verify-ops/`, and ran live in `migration_cluster` mode at the detached verified head. All four result files record `git_head` `b16bb514f8568cf997b4f19f734c805bb3be8e37`, `git_dirty: false`, the pinned mapping and tolerance hashes, the connectivity fingerprint above, no warnings, and harness verdict `PASS`.

| Unit | Harness result | Tier 4 ops | Tier 4 checks | Verifier ops sha256 distinct from batch |
|---|---:|---:|---:|---|
| `ratingPeriods` | `.migration/recon/wave-3/w3-b01/ratingPeriods/result.json` | 2 | 2 | yes (`b75dc04cad12…`) |
| `creditNotes` | `.migration/recon/wave-3/w3-b01/creditNotes/result.json` | 2 | 2 | yes (`2a0d9cc6c4bb…`) |
| `subscriptions` | `.migration/recon/wave-3/w3-b01/subscriptions/result.json` | 3 | 3 | yes (`4e1222ff0ad3…`) |
| `usageEvents` | `.migration/recon/wave-3/w3-b01/usageEvents/result.json` | 2 | 2 | yes (`0e75ec1f2af4…`) |

## Probe results beyond the gate

Machine-readable probe output is committed at `.migration/recon/wave-3/w3-b01/probe-results.json`.

- Populations were non-empty and equal on both sides: `ratingPeriods` 3/3, `creditNotes` 5/5, `subscriptions` 70/70, `usageEvents` 817/817.
- Key sets matched exactly for every unit; sorted first and last key boundary checks matched; duplicate-key row count was zero on both sides for every unit.
- Null/missing rates matched field by field. Notably `subscriptions.endsOn` is null/missing for 70/70 rows on both sides and `subscriptions.suspendedOn` for 69/70 rows on both sides.
- Scalar minimum/maximum boundary checks matched for mapped fields with non-null values on both sides.
- No embed arrays are declared for these four units, so there were no embed-length distributions to compare.
- Spot checks matched: rating-period distinct tenants, credit-note remaining-amount sum, subscription distinct statuses, usage-event units sum and distinct kinds.
- Outbound references were checked only against merged lower-wave collections (`tenants` from wave 2 and `plans` from wave 1): 3/3 `ratingPeriods`, 5/5 `creditNotes`, 70/70 `subscriptions` tenant references, 70/70 `subscriptions` plan references, and 817/817 `usageEvents` tenant references resolved; none were null or missing.
- The `subscriptions` extended-reference plan copies matched their parent plan rows for all 70 subscriptions.

## Findings

No migration findings.

Operational note: the first `usageEvents` harness attempt hit the known Atlas M0 TLS handshake flake before any grading tier completed, wrote only an `ERROR` artifact, was deleted, and the whole unit run was retried once successfully. This is not a data finding.
