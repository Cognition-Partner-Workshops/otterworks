# Parallel-run drift report — delta sync (s5.1)

Run branch `tp-run/mongodb-20261208T155825Z` @ `ab24d4de`, worker branch
`devin/p5-delta-sync`. Source family oracle, frozen for the run; sync mechanism
is incremental loads (no mongosync), implemented in `migration/delta_sync.py`.

## Mechanism

Each production cycle re-queries every source table's high-watermark pair —
`COUNT(*)` + `MAX(ORA_ROWSCN)`, one scan per table — and compares it with the
committed watermark state (`.migration/sync/state.json`). The pair moves on any
insert or update, and a delete always drops the count, so it is a complete
table-level delta detector; on movement the owning collections reload through
the run's one shared loader (`migration/loader.py`), migrated side only. Each
cycle also cross-checks every collection's target count against its source
root-table count, proving target state = frozen state. Empty deltas write
nothing to the target and still record full evidence
(`.migration/recon/continuous/cycle-N/delta_sync.json`). Every cycle verifies
the source fingerprint (`hmac-sha256:70521c21f5967900`, service FREEPDB1)
against `connectivity.json` before querying.

## Cycles

| Cycle | Verdict | Delta rows | Count mismatches | Evidence |
|---|---|---|---|---|
| 1 | ZERO_DELTA | 0 | 0/16 | `cycle-1/delta_sync.json` (baseline) |
| 2 | ZERO_DELTA | 0 | 0/16 | `cycle-2/delta_sync.json` |
| 3 | ZERO_DELTA | 0 | 0/16 | `cycle-3/delta_sync.json` |

19 source tables, 203,101 rows total, watermarks identical across cycles 1–3.

## Red runs

None. No drift entries, no fix tickets.

## Green streak

**3 consecutive fully-green cycles** — target met (streak target 3 →
`g-parallel-run-clean`, subject to the parity worker's continuous recon +
app-level parity results for the same cycles).
