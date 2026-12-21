# Finance account status workbook

Run this command from the repository root on the nightly schedule, with the
[lakehouse gateway](../../warehouse/lakehouse/README.md) running:

```sh
python3 warehouse/lakehouse/export.py account_status 2026-11-09 account_status_20261109.psv
```

It queries the account history in Delta as of the requested business date,
and writes the same headerless file: ISO business date, status, currency and
account count per group. Point the workbook at this file, not the Teradata
emulator's same-named parity fixture.

In Excel, define a one-cell named range `AccountStatusExtract` with the full
path to the dated file. Make a blank Power Query and paste
[`account_status.pq`](account_status.pq) into the Advanced Editor. Load the
result to a table, then use a PivotTable with status on rows, currency on
columns, and the sum of AccountCount as values. Change the named cell and
refresh for a different business date. The workbook has no database login;
rows with empty status or currency are unknown, not zero.
