# App analytics ClickHouse benchmark

The candidate uses an integer event key, dictionary-encoded categorical columns,
a materialized UTC nanosecond timestamp and storage byte count, and a lightweight
time projection. The main sort key remains the unique Postgres event ID so only
the dashboard query keeps its existing `FINAL` semantics. Active users uses one
aggregation instead of a correlated scan. Dashboard counts use the typed
columns without joining users; document lookups use a single-match left join
because the copied document IDs are primary keys. Missing dimensions still
produce NULL. The raw epoch-nanosecond string is retained for the existing
Scala reader and for compatibility with old SQL after the replica refresh.

The trial user and resource projections did not prune main-table granules on
the fixture, so the final schema omits them. `event-count.sql` remains unchanged:
ClickHouse already answers it from metadata.

## Reproduce locally

From the repository root, on a machine with Docker and Python 3:

```sh
docker run -d --name otterworks-app-analytics-scratch --network none \
  --ulimit nofile=262144:262144 clickhouse/clickhouse-server:26.10.3.7
docker exec otterworks-app-analytics-scratch clickhouse-client --query 'SELECT version()'
python3 services/analytics-service/scripts/benchmark-clickhouse.py \
  --samples 30 --output "$HOME/app-analytics-benchmark.json"
```

The baseline SQL and schema are read from commit
`fa2e63edc5708b10b8d4d011b4ebf04e9a776d90`; fetch that commit first if
using a shallow clone without it. The runner creates and cleans up two
unique scratch databases and refuses a network-connected container. It
stages the candidate on a copy of the legacy schema, then swaps in the
staged table before measuring reads.

The approved SSM helper returns only bounded command output, so it was not
used to export 2.2 million hosted rows. Instead both variants got the same
deterministic 2,200,000 events, 402 documents and 19 users. The generator
matches the hosted event-type proportions (40% document views, six other
types at 10% each), uniform user/document frequencies, all-document resource
type, approximate 90-day timestamp range, and 80% two-byte and 20% 18-byte
metadata strings. It does not reproduce hosted identifier entropy, physical
parts, query traffic, or client/network latency.

Both variants ran on the same ClickHouse 26.10.3.7 server, with two threads,
result caching disabled and matching warm-cache conditions. Each variant had
one discarded warm-up, then 30 measured runs, alternating which variant
went first. Time-window queries use the fixed strict cutoff
`2026-12-04T00:00:00.123456789Z`. Timed queries use `FORMAT Null` to
isolate query execution from JSON serialization and transport. Distinct
query IDs link the runs to completed, initial `QueryFinish` rows in
`system.query_log`. p95 is `quantileExact(0.95)(query_duration_ms)`.
Reported bytes are `read_bytes` per run, identical across the samples for
each case and variant.

The parity check is separate from timing and hashes the complete ordered
`JSONEachRow` stream that the Scala repository consumes, including NULLs
and nanosecond timestamp strings. The script compares the hash and row
count before running each pair. It also checks an empty time range, a
missing document dimension, duplicate rows in unmerged parts, a strict
cutoff boundary, and tied timestamps. No Scala parser changed.

## Results

| Query | Samples (before / after) | Bytes read per run (before → after) | Change | p95 ms (before → after) | Change | Matching rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| active-users | 30 / 30 | 231,696,620 → 1,736,640 | -99.3% | 253 → 18 | -92.9% | 19 |
| dashboard-summary | 30 / 30 | 281,149,751 → 39,600,000 | -85.9% | 333 → 30 | -91.0% | 1 |
| document-stats | 30 / 30 | 271,918,678 → 124,215,958 | -54.3% | 205 → 129 | -37.1% | 5,491 |
| event-count | 30 / 30 | 16 → 16 | 0.0% | 1 → 1 | 0.0% | 1 |
| export-data | 30 / 30 | 47,066,907 → 15,822,720 | -66.4% | 88 → 31 | -64.8% | 186,692 |
| storage-usage (all users) | 30 / 30 | 516,548,896 → 180,840,000 | -65.0% | 344 → 161 | -53.2% | 660,000 |
| storage-usage (one user) | 30 / 30 | 516,548,896 → 180,840,000 | -65.0% | 202 → 121 | -40.1% | 34,737 |
| top-content | 30 / 30 | 105,754,513 → 17,431,926 | -83.5% | 193 → 50 | -74.1% | 186,692 |
| user-activity | 30 / 30 | 441,517,336 → 180,840,000 | -59.0% | 191 → 131 | -31.4% | 115,790 |

Recorded run prefix: `app-analytics-e2fa74e2d9de489fa1829ccd94134ee3`. All result hashes
matched for baseline and candidate, including the edge checks:

```text
Case                         Rows  SHA-256 (ordered JSONEachRow)
active-users                   19  388d4d8172cf0be1cb49798abc35f4c9523d9103dcd10a69f3b10fb0ee0023c3
dashboard-summary               1  dfd1b9b02361816d2756ba07fe87bb8c71c91588d53495cf2de6746dd4432dca
document-stats               5491  da07ef5bb9bc4468a563e44ea8430f18789a2b52bf08ab01de98ade1fdfad3d2
event-count                     1  820bf6978fc4bd783f370aee316d276555a48b1647efff62b7317623d4c4db7b
export-data                186692  6ee07e1e3a9cdb3cba7a579f84298cb94ff3f85ef4f61d032f7f375d7c719ffc
storage-usage/1            660000  4aaa4c12de2d1790ecc93e7dd05f09d2779ae730ecb78756409493b941f855d3
storage-usage/0             34737  920da9f2d7d4fca5e95584d58ef45ff393da9301e954e903e02004e6e045171c
top-content                186692  d8de7da208dab8c3ef005e19097f11c684d8ec9ba9b0a279dd52be74bb4861f0
user-activity              115790  7c56d923aaa4fb7044df70952beb6ee48ee65cd710e288058eb7611f822a8788
edge document-stats             6  55b78ce7925585fc446c73621dcfd31d893252ac1a777c91a492078770fb5178
edge active-users               0  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
edge dashboard-summary          1  f16ea0b4c41507607146ec4ffeb3ca0a7fcb2c748011694b1b28bedc2b17a3b0
edge export-data           186696  4d06242b939a8a4bc3ab4cbd8d54ebf86e29767d9e6ec9be6cfc28e428ec9172
edge top-content           186696  d883ae22fba7532a833367b52f46cb63115a0128c8ecfc675acf22da3eb616b4
```

## Storage and refresh cost

| Metric | Baseline | Candidate | Change |
| --- | ---: | ---: | ---: |
| Event table bytes on disk | 63,331,443 | 94,026,285 | +48.5% |
| Four inserts, total server ms | 2,261 | 2,108 | -6.8% |
| Event table merge work, total ms | 2,624 | 2,107 | -19.7% |

Disk use is for the active event parts after merging and includes the
projection and materialized columns. Insert time is the sum of four
completed synthetic `INSERT SELECT` durations; merge time is the sum of
completed `MergeParts` durations. These are single-load observations, not
a demonstrated improvement in refresh time. The scratch run did not time
PostgreSQL extraction, CSV transport, or the peak disk use while both the
old and staged snapshots exist. No hosted changes were made.
