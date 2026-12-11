"""Build optional read-side tables from the frozen dw_copy fixture over SSM."""

import json
import shlex
from uuid import uuid4

from hosted import ROOT, Hosted, b64

SNAPSHOTS = {
    "billing_opt_metrics": "snapshot_metrics.sql",
    "billing_opt_invoices": "snapshot_invoices.sql",
}
TABLE_NAMES = ", ".join(f"'{table}'" for table in SNAPSHOTS)


def build(host):
    existing = host.sql(
        "SELECT name FROM system.tables "
        f"WHERE database = 'dw_copy' AND name IN ({TABLE_NAMES})"
    ).splitlines()
    if existing:
        names = ", ".join(json.loads(row)[0] for row in existing)
        raise RuntimeError(f"Snapshot tables already exist; refusing to overwrite: {names}")

    for table, filename in SNAPSHOTS.items():
        query_id = f"dw_copy_snapshot_{uuid4().hex}_{table}"
        sql = b64((ROOT / filename).read_text())
        command = (
            f'printf %s {sql} | base64 -d | "${{CH[@]}}" --database=dw_copy '
            "--max_threads=2 --max_execution_time=120 --max_memory_usage=2147483648 "
            "--max_bytes_before_external_group_by=268435456 "
            f"--query_id={shlex.quote(query_id)}"
        )
        host.run(command, timeout=150)
        print(f"{table}: {query_id}", flush=True)
    print(
        host.sql(
            "SELECT table, sum(rows), sum(bytes_on_disk) FROM system.parts "
            f"WHERE active AND database = 'dw_copy' AND table IN ({TABLE_NAMES}) "
            "GROUP BY table ORDER BY table"
        ),
        end="",
    )


if __name__ == "__main__":
    build(Hosted())
