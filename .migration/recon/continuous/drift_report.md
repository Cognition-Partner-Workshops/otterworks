# Parallel-run drift report (UNT22-21, parity worker)

Run branch: `tp-run/mongodb-20261208T155825Z` · evidence branch: `devin/p5-parity-queries`
Window: phase p5 parallel run, cycles 1–3 (2026-12-09), against frozen source
FREEPDB1 (`hmac-sha256:70521c21f5967900`) and target `tp_mongodb_20261208T155825Z`
on the Atlas migration cluster. Mapping `map-draft-2` / tolerances `tol-2`.

## Red runs

None. No drift observed in any tier, collection, or parity surface across the
three cycles. No fix tickets opened.

## Green streak

**3 consecutive fully-green cycles** (cycle-1, cycle-2, cycle-3): each cycle
recon continuous mode 16/16 units PASS plus app-level parity 12/12 surfaces PASS.
Target met → evidence for gate `g-parallel-run-clean` (manager owns the gate).

## Documented deviations and normalizations (constant across cycles, not drift)

1. **Fixture-oracle stand-in for pkg_* surfaces** — `pkg_plans`/`pkg_rating`/
   `pkg_invoicing`/`pkg_dunning` are not executable by the frozen source's RO
   principal (PLS-00904), so pkg-dependent parity surfaces use the fixture oracle
   for the oracle side per the wave-2/3 precedent. Attribution is recorded per
   surface in each cycle's `parity.json`; the static tables those packages read
   were verified byte-identical between fixture and frozen source at fixture
   assembly (except `usage_events`).
2. **`/usage` method deviation** — fixture `usage_events` differ from the frozen
   source for the static tenants, so a direct fixture stand-in is invalid there.
   `/usage` parity = byte comparison oracle-backend(fixture) vs
   mongodb-backend(rehearsal mongo) on identical fixture data, plus an
   availability/shape check of the Atlas endpoint on production data (heavy
   tenant `1ebff090-…`, period 2026-02-01..2026-02-28, keys
   `{summary, rating, events}`). Flagged to the manager.
3. **Timestamp normalization** — parity truncates ISO-8601 timestamps to
   millisecond precision on both sides. BSON datetime is ms-only while Oracle
   TIMESTAMP carries microseconds; the migration accepted ms precision as the
   migrated platform's fixed precision (recon passes under tol-2). Recorded as a
   documented normalization in every comparison, not an exclusion.
4. **Volatile fields excluded by design** — `generated_at` and
   `meta.source.engine` on report surfaces; reconciliation compares balances
   exactly and asserts mongo `status=pass` vs oracle `status=baseline`.

## Environment flakes (not drift)

The demo M0 Atlas cluster's TLS handshake flakes intermittently
(`TLSV1_ALERT_INTERNAL_ERROR`, roughly a third of connects). The recon harness
does not retry; affected unit runs were retried whole with identical inputs
(safe per the harness skill — same inputs, same verdict). Cycle 1: 5 units
needed retries; cycle 2: 0; cycle 3: 3. Parity retries estate-unavailable 503s
(up to 12 attempts with backoff). No flake ever produced a verdict; every
committed `result.json` is a completed PASS run.
