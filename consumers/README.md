# Billing lakehouse consumers

The [consumer registry](registry.yaml) records the teams, run cadence and
Databricks/Delta sources. Service readers query the billing lakehouse via the
finance query gateway (`FINANCE_WAREHOUSE_URL`, default `http://127.0.0.1:8765`).
The [file-fed workbook](bi/README.md) keeps its PSV interface, and the
[partner extract](partner-extract/README.md) keeps its CSV and dry-run SFTP batch.

Use the [lakehouse quickstart](../warehouse/lakehouse/README.md) to seed local
Delta tables and verify all seven consumers against the Teradata emulator.
