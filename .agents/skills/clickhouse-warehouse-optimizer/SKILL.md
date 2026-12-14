---
name: clickhouse-warehouse-optimizer
description: Translate the copied Teradata billing estate to ClickHouse and verify query parity and performance.
---

# Warehouse query workflow

- Use the copied billing tables in `dw_copy` on the hosted
  `otterworks-clickhouse` tenant. Never touch observability tables, including
  `default` and `bot_lab`. Do not overwrite the copied baseline.
- Start from `warehouse/clickhouse/legacy/`. Keep the legacy SQL unchanged
  and put each ClickHouse query in its own file with the same basename. The
  as-copied schema is in `warehouse/clickhouse/schema.sql`.
- If the data has not been loaded, the fixture operator can run
  `make dw-copy-load` with the AWS credentials documented in
  `warehouse/clickhouse/README.md`.
- Run `make dw-copy-benchmark DW_TRANSLATIONS=<directory> DW_REPEATS=3`.
  Keep parity with `expected.json` before evaluating speed. Review both
  `report.md` and per-run metrics in `report.json`.
- State what the source metrics measure. Do not claim dollar savings without
  measured or explicitly modeled costs. If adding a projection or materialized
  view, report its storage and insert overhead along with read-side results.
