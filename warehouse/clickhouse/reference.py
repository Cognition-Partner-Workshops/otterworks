"""Record the source-side reference replay from the deterministic warehouse export."""

import csv
import json
import re
import tempfile
import time
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import seed
from parity import KINDS, fingerprint

ROOT = Path(__file__).resolve().parent
MONEY_FORMAT = "9999999999999.99"


def reference_sql(sql):
    """Resolve only the Teradata constructs in the checked-in source queries."""
    sql = re.sub(r"(?im)^LOCKING ROW FOR ACCESS\s*", "", sql)
    sql = re.sub(r"\bSEL\b", "SELECT", sql)
    top = re.search(r"\bSELECT TOP (\d+)\b", sql)
    sql = re.sub(r"\bSELECT TOP \d+\b", "SELECT", sql).rstrip().rstrip(";")
    if top and "QUALIFY" not in sql:
        sql += "\nLIMIT " + top[1]
    sql = re.sub(r"\bZEROIFNULL\s*\(", "IFNULL(", sql)
    sql = re.sub(r"IFNULL\(([^()]+)\)", r"IFNULL(\1, 0)", sql)
    sql = re.sub(r"NULLIFZERO\(([^()]+)\)", r"NULLIF(\1, 0)", sql)
    sql = re.sub(
        r"ADD_MONTHS\((DATE '[^']+'), (-?\d+)\)", r"(\1 + INTERVAL '\2 months')", sql
    )
    sql = re.sub(
        r"CAST\(CAST\(([\w.]+) AS FORMAT '(YYYY-MM(?:-DD)?)'\) AS CHAR\(\d+\)\)",
        lambda m: (
            f"STRFTIME({m[1]}, '{'%Y-%m-%d' if m[2].endswith('DD') else '%Y-%m'}')"
        ),
        sql,
    )
    sql = re.sub(
        r"CAST\(CAST\(([\w.]+) AS FORMAT '"
        + re.escape(MONEY_FORMAT)
        + r"'\) AS CHAR\(20\)\)",
        r"CAST(CAST(\1 AS DECIMAL(18, 2)) AS VARCHAR)",
        sql,
    )
    sql = sql.replace(" AS DATE FORMAT 'YYYY-MM-DD'", " AS DATE")

    def td_date(match):
        value = int(match[0])
        return f"DATE '{date(1900 + value // 10000, value // 100 % 100, value % 100)}'"

    return re.sub(r"\b1\d{6}\b", td_date, sql)


def load_reference(connection, directory):
    connection.execute("CREATE SCHEMA dw_copy")
    for ddl in (ROOT / "schema.sql").read_text().split(";")[1:]:
        if not ddl.strip():
            continue
        ddl = ddl.split(" ENGINE =")[0].replace(
            "CREATE TABLE IF NOT EXISTS", "CREATE TABLE"
        )
        ddl = re.sub(r"Nullable\((Decimal\(18, 2\)|String)\)", r"\1", ddl)
        ddl = re.sub(r"(\w+_dt) String", r"\1 DATE", ddl)
        connection.execute(ddl)
    for table in seed.COUNTS:
        path = directory / f"{table}.tsv"
        with path.open("w") as out:
            seed.write_table(table, out)
        connection.execute(
            f"COPY dw_copy.{table} FROM ? (DELIMITER '\\t', NULL '\\N', HEADER FALSE)",
            [str(path)],
        )
        path.unlink()


def record(directory):
    oracle = {}
    dbql = []
    with duckdb.connect(
        str(directory / "reference.duckdb"), config={"threads": 2}
    ) as connection:
        load_reference(connection, directory)
        profile = directory / "profile.json"
        connection.execute("SET enable_profiling = 'json'")
        connection.execute("SET profiling_output = ?", [str(profile)])
        for number, (name, kinds) in enumerate(KINDS.items(), 1):
            path = ROOT / "legacy" / f"{name}.sql"
            sql = reference_sql(path.read_text())
            wall, cpu = time.perf_counter(), time.process_time()
            rows = connection.execute(sql).fetchall()
            elapsed, cpu_ms = (
                (time.perf_counter() - wall) * 1000,
                (time.process_time() - cpu) * 1000,
            )
            metrics = json.loads(profile.read_text())
            oracle[name] = fingerprint(rows, kinds)
            dbql.append(
                {
                    "query_id": f"TD-BILL-{number:03}",
                    "query": name,
                    "run_date": datetime.now(UTC).date().isoformat(),
                    "elapsed_ms": round(elapsed, 3),
                    "amp_cpu_time_s": "",
                    "total_io_count": "",
                    "reference_cpu_ms": round(cpu_ms, 3),
                    "reference_rows_scanned": metrics["cumulative_rows_scanned"],
                    "reference_bytes_read": metrics["total_bytes_read"],
                    "run_count": 1,
                }
            )
            print(f"{name}: {len(rows)} rows / {elapsed:.1f} ms", flush=True)
    (ROOT / "expected.json").write_text(json.dumps(oracle, indent=2) + "\n")
    with (ROOT / "source_dbql.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(dbql[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(dbql)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(
        prefix="dw-reference-", dir=Path.home()
    ) as storage:
        record(Path(storage))
