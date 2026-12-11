"""Check hosted translations against the source oracle and report query-log metrics."""

import argparse
import csv
import json
import statistics
import time
from pathlib import Path
from uuid import uuid4

from hosted import ROOT, Hosted
from parity import KINDS
from seed import COUNTS

METRICS = ("duration_ms", "read_rows", "read_bytes", "memory_bytes", "cpu_us")


def query_log(host, ids):
    if not ids:
        return {}
    quoted = ",".join(f"'{i}'" for i in ids)
    sql = f"""
SELECT query_id, query_duration_ms, read_rows, read_bytes, memory_usage,
       ProfileEvents['UserTimeMicroseconds'] + ProfileEvents['SystemTimeMicroseconds']
FROM system.query_log
WHERE event_date >= today() - 1 AND type = 'QueryFinish'
  AND is_initial_query AND query_id IN ({quoted})
LIMIT {len(ids)}
"""
    deadline = time.monotonic() + 35
    while True:
        rows = [json.loads(line) for line in host.sql(sql).splitlines()]
        stats = {
            row[0]: dict(zip(METRICS, map(int, row[1:]), strict=True)) for row in rows
        }
        if len(stats) == len(ids) or time.monotonic() >= deadline:
            return stats
        time.sleep(2)


def markdown(report):
    lines = [
        "# ClickHouse warehouse comparison",
        "",
        (
            "Source: recorded DuckDB reference replay of the Teradata estate SQL. "
            "This is not Teradata production telemetry. Engine read metrics are not "
            "equivalent to Teradata AMP CPU, IO counts, or dollar cost."
        ),
        "",
        (
            "| Query | Status | Source elapsed (ms) | ClickHouse median ms | "
            "Median rows read | Median bytes read | Median memory (bytes) | Median CPU (µs) |"
        ),
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, entry in report["queries"].items():
        medians = entry.get("median", {})
        results = " | ".join(str(medians.get(metric, "—")) for metric in METRICS)
        elapsed = entry["source"][0]["elapsed_ms"]
        lines.append(f"| {name} | {entry['status']} | {elapsed} | {results} |")
    return "\n".join(lines) + "\n"


def run(host, translations, repeats, output):
    oracle = json.loads((ROOT / "expected.json").read_text())
    with (ROOT / "source_dbql.csv").open(newline="") as stream:
        source = list(csv.DictReader(stream))
    files = {path.stem: path for path in translations.glob("*.sql")}
    unexpected = set(files) - set(KINDS)
    if unexpected:
        raise ValueError(f"No legacy query for: {', '.join(sorted(unexpected))}")
    tables = host.sql(
        "SELECT name FROM system.tables WHERE database = 'dw_copy' ORDER BY name LIMIT 100"
    )
    missing = set(COUNTS) - {json.loads(line)[0] for line in tables.splitlines()}
    if missing:
        raise RuntimeError(f"Hosted dw_copy is missing: {', '.join(sorted(missing))}")
    query_sql = {name: path.read_text() for name, path in files.items()}
    report = {
        "database": "dw_copy",
        "repeats": repeats,
        "queries": {
            name: {
                "status": "not translated",
                "source": [row for row in source if row["query"] == name],
                "expected": oracle[name],
                "runs": [],
            }
            for name in KINDS
        },
    }
    prefix = "dw_copy_" + uuid4().hex
    ids = []
    for iteration in range(repeats):
        for name, kind in KINDS.items():
            if name not in query_sql:
                continue
            query_id = f"{prefix}_{iteration + 1}_{name}"
            record = {"query_id": query_id}
            report["queries"][name]["runs"].append(record)
            try:
                result = json.loads(
                    host.sql(query_sql[name], query_id=query_id, kinds=kind)
                )
            except (RuntimeError, ValueError) as error:
                record["error"] = str(error)
                continue
            record.update(result=result, parity=result == oracle[name])
            ids.append(query_id)
    metrics = query_log(host, ids)
    for entry in report["queries"].values():
        runs = entry["runs"]
        if not runs:
            continue
        for result in runs:
            result["metrics"] = metrics.get(result["query_id"])
        if any("error" in result for result in runs):
            entry["status"] = "query failed"
        elif any(not result["parity"] for result in runs):
            entry["status"] = "parity failed"
        elif any(not result["metrics"] for result in runs):
            entry["status"] = "query log missing"
        else:
            entry["status"] = "parity passed"
            entry["median"] = {
                field: statistics.median(result["metrics"][field] for result in runs)
                for field in METRICS
            }
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "report.md").write_text(markdown(report))
    for name, entry in report["queries"].items():
        print(f"{name}: {entry['status']}")
    print(f"Reports: {output / 'report.md'}, {output / 'report.json'}")
    return all(
        r["status"] in {"not translated", "parity passed"}
        for r in report["queries"].values()
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--translations", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 1 or args.repeats > 20:
        parser.error("--repeats must be between 1 and 20")
    if not args.translations.is_dir():
        parser.error("--translations must name an existing directory")
    return 0 if run(Hosted(), args.translations, args.repeats, args.output) else 1


if __name__ == "__main__":
    raise SystemExit(main())
