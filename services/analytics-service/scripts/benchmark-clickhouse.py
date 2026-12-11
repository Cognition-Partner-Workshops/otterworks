#!/usr/bin/env python3
import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RESOURCES = "src/main/resources/clickhouse"
BASE = "fa2e63edc5708b10b8d4d011b4ebf04e9a776d90"
PREFIX = "app_analytics_bench_"
USER = "00000000-0000-0000-0000-100000000001"
DOCUMENT = "00000000-0000-0000-0000-200000000001"
MISSING = "00000000-0000-0000-0000-200000000403"
CUTOFF = "2026-12-04T00:00:00.123456789Z"
ROWS = 2_200_000
CASES = [
    ("active-users", {"cutoff": CUTOFF}),
    ("dashboard-summary", {"cutoff": CUTOFF}),
    ("document-stats", {"document_id": DOCUMENT}),
    ("event-count", {}),
    ("export-data", {"cutoff": CUTOFF}),
    ("storage-usage", {"all_users": 1, "user_id": ""}),
    ("storage-usage", {"all_users": 0, "user_id": USER}),
    ("top-content", {"cutoff": CUTOFF}),
    ("user-activity", {"user_id": USER}),
]


def old_sql(name):
    return subprocess.check_output(
        ["git", "show", f"{BASE}:services/analytics-service/{RESOURCES}/{name}.sql"],
        cwd=ROOT, text=True,
    )


class Benchmark:
    def __init__(self, container):
        self.container = container
        self.tag = f"app-analytics-{uuid.uuid4().hex}"
        self.variants = ("baseline", "candidate")
        self.databases = {v: f"{PREFIX}{v}_{self.tag[-8:]}" for v in self.variants}

    def command(self, sql, args):
        return [
            "docker", "exec", self.container, "clickhouse-client",
            "--max_threads=2", "--use_query_cache=0", "--log_queries=1",
            *args, "--query", sql,
        ]

    def sql(self, sql, *args):
        return subprocess.check_output(self.command(sql, args), text=True)

    def verify_scratch(self):
        network, ports = subprocess.check_output(
            ["docker", "inspect", "--format", "{{.HostConfig.NetworkMode}} {{len .HostConfig.PortBindings}}", self.container],
            text=True,
        ).split()
        if network != "none" or ports != "0" or self.sql("SELECT version()").strip() != "26.10.3.7":
            raise SystemExit("Use a network-isolated ClickHouse 26.10.3.7 Docker container with no published ports.")

    def query(self, variant, name):
        sql = old_sql(name) if variant == "baseline" else (ROOT / RESOURCES / f"{name}.sql").read_text()
        return sql.replace("app_analytics.", f"{self.databases[variant]}.").strip().rstrip(";")

    def stats(self, tag_prefix):
        self.sql("SYSTEM FLUSH LOGS")
        result = self.sql(f"""
            SELECT replaceRegexpOne(query_id, '-[0-9]+$', '') AS run_group, count() AS samples,
                   min(read_bytes) AS min_bytes, max(read_bytes) AS max_bytes,
                   quantileExact(0.95)(query_duration_ms) AS p95_ms
            FROM system.query_log
            WHERE startsWith(query_id, '{tag_prefix}') AND is_initial_query = 1 AND type = 'QueryFinish'
            GROUP BY run_group
            FORMAT JSONEachRow
        """, "--output_format_json_quote_64bit_integers=0")
        return {row["run_group"]: row for row in map(json.loads, result.splitlines())}

    def prepare(self):
        tables = {"baseline": "analytics_events", "candidate": "analytics_events_incoming_native"}
        for variant, db in self.databases.items():
            for schema_variant in (("baseline",) if variant == "baseline" else self.variants):
                schema = old_sql("schema") if schema_variant == "baseline" else (ROOT / RESOURCES / "schema.sql").read_text()
                schema = schema.replace("app_analytics.", f"{db}.").replace(
                    "CREATE DATABASE IF NOT EXISTS app_analytics ", f"CREATE DATABASE IF NOT EXISTS {db} "
                )
                self.sql(schema, "--multiquery")
            self.sql(f"SYSTEM STOP MERGES {db}.{tables[variant]}")
            for table, prefix, count in (("users", 1, 19), ("documents", 2, 402)):
                cols = "id, created_at" if table == "users" else "id, content_type, created_at"
                content_type = "" if table == "users" else "'text/markdown', "
                self.sql(f"""
                    INSERT INTO {db}.{table} ({cols})
                    SELECT concat('00000000-0000-0000-0000-{prefix}', leftPad(toString(number + 1), 11, '0')),
                           {content_type}'2026-09-12 00:00:00+00'
                    FROM numbers({count})
                """)
        for batch, start in enumerate(range(0, ROWS, ROWS // 4)):
            for variant, db in self.databases.items():
                identifier = "toString(n + 1)" if variant == "baseline" else "toInt64(n + 1)"
                self.sql(f"""
                    INSERT INTO {db}.{tables[variant]}
                        (id, event_id, event_type, user_id, resource_id, resource_type, metadata, occurred_at)
                    WITH number AS n, n % 10 AS bucket
                    SELECT {identifier}, toString(reinterpretAsUUID(MD5(toString(n)))),
                           multiIf(bucket < 4, 'document.viewed', bucket = 4, 'document.shared',
                                   bucket = 5, 'document.created', bucket = 6, 'document.edited',
                                   bucket = 7, 'storage.released', bucket = 8, 'storage.allocated',
                                   'collab.session_started'),
                           concat('00000000-0000-0000-0000-1', leftPad(toString(n % 19 + 1), 11, '0')),
                           concat('00000000-0000-0000-0000-2', leftPad(toString(intDiv(n, 19) % 402 + 1), 11, '0')),
                           'document',
                           multiIf(bucket = 7, '{{"bytes":"102400"}}', bucket = 8, '{{"bytes":"104857"}}', '{{}}'),
                           toString(1789226276001115222 + 3534543879 * n)
                    FROM numbers({start}, {ROWS // 4})
                """, f"--query_id={self.tag}-insert-{variant}-{batch}")
        db = self.databases["candidate"]
        self.sql(f"EXCHANGE TABLES {db}.analytics_events AND {db}.{tables['candidate']}")
        self.sql(f"DROP TABLE {db}.{tables['candidate']} SYNC")
        for variant, db in self.databases.items():
            self.sql(f"SYSTEM START MERGES {db}.analytics_events")
            self.sql(f"OPTIMIZE TABLE {db}.analytics_events FINAL", f"--query_id={self.tag}-merge-{variant}-0")
        self.sql("SYSTEM FLUSH LOGS")
        return {
            variant: json.loads(self.sql(f"""
                SELECT
                    (SELECT sum(query_duration_ms) FROM system.query_log
                     WHERE startsWith(query_id, '{self.tag}-insert-{variant}-')
                       AND is_initial_query = 1 AND type = 'QueryFinish') AS insert_ms,
                    (SELECT sum(duration_ms) FROM system.part_log WHERE database = '{db}'
                       AND table = 'analytics_events' AND event_type = 'MergeParts') AS merge_ms,
                    sum(rows) AS rows, sum(bytes_on_disk) AS bytes_on_disk
                FROM system.parts WHERE database = '{db}' AND table = 'analytics_events' AND active
                FORMAT JSONEachRow
            """, "--output_format_json_quote_64bit_integers=0")) for variant, db in self.databases.items()
        }

    def fingerprint(self, sql, params):
        digest = hashlib.sha256()
        count = 0
        with subprocess.Popen(self.command(sql + " FORMAT JSONEachRow", params), stdout=subprocess.PIPE) as process:
            for row in process.stdout:
                digest.update(row)
                count += 1
            if process.wait():
                raise subprocess.CalledProcessError(process.returncode, process.args)
        return {"rows": count, "sha256": digest.hexdigest()}

    def parity(self, name, params):
        result = [self.fingerprint(self.query(variant, name), params) for variant in self.variants]
        if result[0] != result[1]:
            raise ValueError(f"{name} {params}: parity mismatch: {result}")
        return result[0]

    @staticmethod
    def params(values):
        return [f"--param_{key}={value}" for key, value in values.items()]

    def run(self, samples):
        output = {}
        for case, (name, values) in enumerate(CASES):
            label = f"{name}/{values['all_users']}" if "all_users" in values else name
            params = self.params(values)
            queries = {variant: self.query(variant, name) + " FORMAT Null" for variant in self.variants}
            parity = self.parity(name, params)
            for repetition in range(samples + 1):
                order = self.variants if repetition % 2 == 0 else self.variants[::-1]
                for variant in order:
                    phase = "warmup" if repetition == 0 else "sample"
                    query_id = f"{self.tag}-{phase}-{case}-{variant}-{repetition}"
                    self.sql(queries[variant], *params, f"--query_id={query_id}")
            stats = self.stats(f"{self.tag}-sample-{case}-")
            output[label] = {"parity": parity}
            for variant in self.variants:
                row = stats[f"{self.tag}-sample-{case}-{variant}"]
                if row["samples"] != samples or row["min_bytes"] != row["max_bytes"]:
                    raise ValueError(f"{label}: unexpected query log sample count or bytes: {row}")
                output[label][variant] = row
            print(label, json.dumps(output[label]), flush=True)
        return output

    def edge_cases(self):
        first = 1796342400123456789
        data = io.StringIO()
        csv.writer(data).writerows([
            (2200001, "edge-a", "document.viewed", USER, MISSING, "document", "{}", first),
            (2200002, "edge-b", "file.uploaded", USER, MISSING, "file", "{}", first + 1),
            (2200003, "edge-c", "file.uploaded", USER, MISSING, "file", "{}", first + 1),
        ])
        for db in self.databases.values():
            self.sql(f"SYSTEM STOP MERGES {db}.analytics_events")
            insert = f"""
                INSERT INTO {db}.analytics_events
                    (id,event_id,event_type,user_id,resource_id,resource_type,metadata,occurred_at)
                FORMAT CSV
{data.getvalue()}"""
            self.sql(insert)
            self.sql(insert)
        checks = [
            ("document-stats", {"document_id": MISSING}),
            ("active-users", {"cutoff": "2100-01-01T00:00:00Z"}),
            ("dashboard-summary", {"cutoff": CUTOFF}),
            ("export-data", {"cutoff": CUTOFF}),
            ("top-content", {"cutoff": CUTOFF}),
        ]
        return {name: self.parity(name, self.params(values)) for name, values in checks}


def main():
    parser = argparse.ArgumentParser(description="Compare app analytics on isolated local ClickHouse.")
    parser.add_argument("--container", default="otterworks-app-analytics-scratch")
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.samples < 30:
        parser.error("at least 30 samples per query and variant are required")
    benchmark = Benchmark(args.container)
    benchmark.verify_scratch()
    try:
        overhead = benchmark.prepare()
        print("overhead", json.dumps(overhead), flush=True)
        results = benchmark.run(args.samples)
        edges = benchmark.edge_cases()
        args.output.write_text(json.dumps({
            "tag": benchmark.tag, "overhead": overhead, "queries": results, "edge_parity": edges,
        }, indent=2) + "\n")
    finally:
        for db in benchmark.databases.values():
            benchmark.sql(f"DROP DATABASE IF EXISTS {db} SYNC")


if __name__ == "__main__":
    sys.exit(main())
