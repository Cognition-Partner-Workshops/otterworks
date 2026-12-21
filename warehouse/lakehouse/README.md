# Local billing lakehouse

The seven registered consumers use a common, read-only billing query gateway.
Only named queries are accepted; dates and filters are bound parameters. The
local gateway listens on loopback and reads Delta files. No workspace,
Databricks credentials, live SFTP, or Excel installation is needed for parity.

## Reproduce parity

From the repository root with Docker, Python 3 and Java 17:

```sh
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
make sfx-teradata-up NS=billing-delta ROWS_PER_TABLE=2000 BUSINESS_DATE=20261109
make sfx-billing-delta-parity NS=billing-delta BUSINESS_DATE=20261109
make sfx-teradata-down NS=billing-delta
```

The check snapshots emulator **base tables** into Delta, registers the two
invoice views, and queries them through the same gateway used by the services.
The expected data comes from the original queries executed against the running
emulator, not from canned output. It freezes the query clock, compares ordered
columns/rows (exact financial amounts, tolerance only for division metrics),
and compares the final partner CSV and workbook PSV byte-for-byte. To rerun the
legacy warehouse chain with existing landing files, use `make sfx-teradata-run`
with the same namespace and business date.

Spark resolves Delta 3.3.2 jars using Maven. If your environment only allows
pre-downloaded jars, set `DELTA_SPARK_JARS` to a comma-separated list of local
paths to `delta-spark_2.12-3.3.2.jar` and `delta-storage-3.3.2.jar`.

## Run the local gateway

After starting the emulator and installing the parity dependencies, use its
`TD_PG_PORT` (the port printed by `make sfx-teradata-up`) to create a reusable
local snapshot:

```sh
export SPARK_LOCAL_IP=127.0.0.1
TD_PG_PORT=54738 warehouse/.venv/bin/python warehouse/lakehouse/seed_delta.py "$HOME/billing-delta"
warehouse/.venv/bin/python warehouse/lakehouse/gateway.py --delta-root "$HOME/billing-delta"
```

Point the consumers at `FINANCE_WAREHOUSE_URL=http://127.0.0.1:8765`. Run
them on the same host as the gateway; see [example schedules](crontab.example)
for the two file consumers.

The optional workspace backend is not exercised or deployed by these commands.
It expects the same nine tables and two views in an existing Databricks schema.
When a workspace is available, run the gateway with `--databricks` and the
Databricks SQL Connector (3.0+), configuring `DATABRICKS_SERVER_HOSTNAME`,
`DATABRICKS_HTTP_PATH`, `DATABRICKS_CATALOG`, `DATABRICKS_SCHEMA` (defaults to
`billing`), and a provisioned `DATABRICKS_TOKEN`. Consumer settings are unchanged.
