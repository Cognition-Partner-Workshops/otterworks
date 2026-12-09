run_id: UNT22-19
manifest_sha: 1a21dbcb1439

# Verify report: wave 4 batch w4-b01

Verifier result recorded for manager grading: PASS. This report is evidence input only; it is not a merge assertion.

## Scope and pins

- Batch: `w4-b01`
- Units: `ratingResults`, `invoices`
- Verified head: `036261e90539454037eeece9c4d2f5e459051847`, checked out detached before the live harness runs
- Mapping: `map-draft-2`, sha256 `ca9c4ea572816b70c2d7151df9cc7fc7adad00662a2bbf7b82a3604c40c0e52a`; the file bytes matched this pin exactly
- Tolerances: `tol-2`, sha256 `2b53516a3e9760fc3efdef0e3e6ddcf1099cad57be292a04df19336bf9d53bad`; the file bytes matched this pin exactly
- Source: live Oracle service `FREEPDB1`; recorded source fingerprint `hmac-sha256:70521c21f5967900`, matching `.migration/connectivity.json`
- Target: migration cluster database `tp_mongodb_20261208T155825Z`; verifier wrote nothing to it

## Independent live recon evidence

Each run was scoped with `--collections` to its unit, used verifier-written Tier-4 ops under `verify-ops/`, and ran live in `migration_cluster` mode at the detached verified head. Both result files record `git_head` `036261e90539454037eeece9c4d2f5e459051847`, `git_dirty: false`, the pinned mapping and tolerance hashes, the connectivity fingerprint above, no warnings, redacted and salted output, and harness verdict `PASS`.

| Unit | Harness result | Tier 4 ops | Tier 4 checks | Verifier ops sha256 | Distinct from batch ops |
|---|---:|---:|---:|---:|---|
| `ratingResults` | `.migration/recon/wave-4/w4-b01/ratingResults/result.json` | 2 | 2 | `0cf42f9174057e27e0eb447511dbe54b934a06ec3135a16d122e76039ad4a7ec` | yes |
| `invoices` | `.migration/recon/wave-4/w4-b01/invoices/result.json` | 5 | 5 | `0999b53e97f179b0640104a08174f7c245c57f29fe9e3aa9ca63bdeee2ad54b0` | yes |

## Probe results beyond the gate

Machine-readable probe output is committed at `.migration/recon/wave-4/w4-b01/verify-probes.json`.

- Populations were non-empty and equal on both sides: `ratingResults` 3/3, `invoices` 4/4, invoice `lines` 4/4, and `dunningAttempts` 1/1.
- Duplicate-key row count was zero on both sides for root invoice/rating keys and for the embedded `(invoice, lineNo)` and `(invoice, attemptNo)` keys.
- Null/missing rates matched field by field for every mapped root, copied, line, and dunning field.
- Boundary checks matched for minimum and maximum values and boundary key sets on rating units/amounts/timestamps, invoice totals/statuses/timestamps, line numbers/amounts, and dunning schedules/statuses.
- Embed-array length distributions matched Oracle child-row counts exactly: `lines` `{0: 2, 2: 2}` and `dunningAttempts` `{0: 3, 1: 1}` on both sides, with zero per-invoice count mismatches.
- Full-population verifier Tier-4 ops covered rating result keys and amounts, invoice totals/statuses, invoice line rows and rollups, invoice status rollups, and dunning attempt rows.
- Independent salted spot digests over full rows matched for rating results, invoice headers, invoice lines, and dunning attempts.
- Outbound references were checked only against merged lower-wave collections (`tenants`, `ratingPeriods`, and `subscriptions`): all distinct `ratingResults.periodId` (3), `ratingResults.subscriptionId` (1), `invoices.tenantId` (4), `invoices.periodId` (2), and dunning `tenantId` (1) references resolved; missing count was zero.
- No reference into a sibling batch of wave 4 was probed or found.

## Findings

No migration findings.

Operational note: the first `ratingResults` harness invocation hit the known Atlas M0 TLS handshake flake before any grading tier completed and produced no graded result; the unit run was retried from scratch and passed. `invoices` passed on its first completed invocation. This is not a data finding.
