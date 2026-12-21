import argparse
import configparser
import json
import runpy
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


AS_OF = date(2026, 12, 21)
SCRIPTS = Path(__file__).with_name("scripts")
GIB = 1024**3


def history(as_of):
    latest_partition = None
    quarantine_bytes = 24 * GIB
    for day_index in range(21):
        day = as_of - timedelta(days=20 - day_index)
        stale = 10 <= day_index <= 12 or day_index >= 17
        if not stale:
            latest_partition = day
        reported_freed_bytes = (2 + day_index % 3) * GIB
        copy_failed = day_index in (18, 20)
        quarantine_bytes += reported_freed_bytes - int(copy_failed) * GIB
        runs = [
            (time(2, 0), "analytics_daily", 310, 0, {
                "events_read": 93812 + 827 * day_index,
                "s3_report_written": True,
                "latest_warehouse_partition": latest_partition.isoformat(),
                "log": (
                    'ERROR: PostgreSQL update failed: column "bytes_uploaded" of relation '
                    '"analytics_daily_summary" does not exist' if stale else "Updated PostgreSQL daily aggregates"
                ),
            }),
            (time(2, 30), "storage_cleanup_daily", 249, 0, {
                "quarantine_bytes": quarantine_bytes,
                "oldest_quarantined_object_days": 40 + day_index,
                "objects_failed": int(copy_failed),
                "reported_freed_bytes": reported_freed_bytes,
            }),
            (time(5, 0), "user_activity_daily", 96, 0, {
                "latest_warehouse_partition": latest_partition.isoformat(),
            }),
        ]
        if day.weekday() == 6:
            archive_ok = day_index < 14
            runs.extend([
                (time(3, 0), "audit_archive_weekly", 415, int(not archive_ok), {
                    "log": "Archive uploaded" if archive_ok else "FATAL: archive upload timed out",
                }),
                (time(4, 0), "search_reindex_weekly", 338, 0, {"documents_indexed": 14018 + day_index}),
            ])
        for start, job, seconds, exit_code, evidence in sorted(runs):
            started = datetime.combine(day, start, timezone.utc)
            yield {
                "job": job,
                "started_at": started.isoformat(),
                "finished_at": (started + timedelta(seconds=seconds)).isoformat(),
                "exit_code": exit_code,
                **evidence,
            }


def local_config():
    config = configparser.ConfigParser()
    config.read_dict({
        "aws": {"access_key": "unused", "secret_key": "unused", "region": "us-east-1"},
        "database": {"host": "localhost", "port": "5432", "database": "warehouse",
                     "user": "etl", "password": "unused"},
        "s3": {"file_storage_bucket": "files", "quarantine_bucket": "quarantine",
               "data_lake_bucket": "lake", "analytics_prefix": "analytics"},
    })
    config.read = Mock()
    return config


def replay(job, healthy):
    s3, database = Mock(), Mock()
    object_key = "files/February_design_review.zip"
    paginator = SimpleNamespace(paginate=lambda **_: [{
        "Contents": [{"Key": object_key, "Size": GIB, "LastModified": datetime.now(timezone.utc)}],
    }])
    s3.get_paginator.return_value = paginator
    if not healthy:
        s3.copy_object.side_effect = RuntimeError("503 SlowDown")
        database.cursor.return_value.execute.side_effect = RuntimeError(
            'column "bytes_uploaded" of relation "analytics_daily_summary" does not exist'
        )

    table = Mock()
    table.scan.return_value = {"Items": (
        [{"eventType": "file_uploaded", "userId": "u-7a9d", "fileId": "f-c209", "sizeBytes": 381404}]
        if job == "analytics_daily" else []
    )}
    sqs = SimpleNamespace(receive_message=lambda **_: {})
    boto3 = ModuleType("boto3")
    boto3.client = lambda name, **_: {"s3": s3, "sqs": sqs}[name]
    boto3.resource = lambda name, **_: {"dynamodb": SimpleNamespace(Table=lambda _: table)}[name]
    psycopg2 = ModuleType("psycopg2")
    psycopg2.connect = lambda **_: database

    exit_code = 0
    with patch.dict(sys.modules, {"boto3": boto3, "psycopg2": psycopg2}), patch(
        "configparser.ConfigParser", return_value=local_config()
    ):
        try:
            runpy.run_path(str(SCRIPTS / f"{job}.py"), run_name="__main__")
        except SystemExit as exc:
            exit_code = exc.code

    result = {
        "exit_code": exit_code,
        "warehouse_committed": database.commit.called,
        "objects_removed": s3.delete_object.call_count,
    }
    for call in s3.put_object.call_args_list:
        if call.kwargs["Key"].endswith("/report.json"):
            result["report"] = json.loads(call.kwargs["Body"])
    return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    archive = commands.add_parser("history")
    archive.add_argument("--as-of", type=date.fromisoformat, default=AS_OF)
    run = commands.add_parser("run")
    run.add_argument("job", choices=("analytics_daily", "storage_cleanup_daily"))
    run.add_argument("--healthy", action="store_true")
    args = parser.parse_args()
    if args.command == "history":
        for row in history(args.as_of):
            print(json.dumps(row))
        return 0
    result = replay(args.job, args.healthy)
    print(json.dumps(result))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
