"""Run the cron script and Airflow tasks against PostgreSQL 16 and Moto S3."""

from __future__ import annotations

import configparser
import gzip
import json
import runpy
import subprocess
import time
from contextlib import closing
from datetime import UTC, date, datetime, timedelta

import boto3
import psycopg2
import pytest
from airflow.providers.amazon.aws.hooks.s3 import S3Hook
from botocore.exceptions import ClientError
from moto import mock_aws

import otterworks_user_activity_report as activity
from conftest import LEGACY_SCRIPTS_DIR

BUCKET = "activity-fixtures"
PREFIX = "analytics/daily"
REPORTS = "reports/user-activity"
DATE = "2024-03-07"
NOW = datetime(2024, 3, 7, 5, tzinfo=UTC)
DAILY_KEY = f"{REPORTS}/{DATE}/activity_report.json"
USERS_KEY = f"{REPORTS}/{DATE}/user_summaries.jsonl"
LATEST_KEY = f"{REPORTS}/latest/activity_report.json"


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=180
    ).stdout.strip()


@pytest.fixture(scope="module")
def postgres_settings():
    container = docker(
        "run",
        "--detach",
        "--rm",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_PASSWORD=fixture",
        "--health-cmd",
        "pg_isready -h 127.0.0.1 -U postgres",
        "--health-interval",
        "1s",
        "--health-retries",
        "45",
        "postgres:16",
    )
    try:
        deadline = time.monotonic() + 60
        while (
            status := docker("inspect", "--format", "{{.State.Health.Status}}", container)
        ) != "healthy":
            if status == "unhealthy" or time.monotonic() >= deadline:
                pytest.fail(
                    f"PostgreSQL 16 fixture did not become healthy: {docker('logs', container)}"
                )
            time.sleep(1)
        port = docker("port", container, "5432/tcp").rsplit(":", 1)[1]
        yield dict(
            host="127.0.0.1", port=port, dbname="postgres", user="postgres", password="fixture"
        )
    finally:
        docker("rm", "--force", "--volumes", container)


@pytest.fixture(scope="module")
def seeded_postgres(postgres_settings):
    with closing(psycopg2.connect(**postgres_settings)) as conn, conn, conn.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE analytics_daily_summary (
                report_date date PRIMARY KEY,
                active_users bigint NOT NULL,
                active_documents bigint NOT NULL,
                active_files bigint NOT NULL,
                total_events bigint NOT NULL,
                documents_created bigint NOT NULL,
                documents_edited bigint NOT NULL,
                comments_added bigint NOT NULL,
                files_uploaded bigint NOT NULL,
                files_shared bigint NOT NULL,
                files_deleted bigint NOT NULL,
                bytes_uploaded bigint NOT NULL
            )
        """)
        for offset in range(-1, 32):
            day = NOW.date() - timedelta(days=offset)
            cursor.execute(
                "INSERT INTO analytics_daily_summary VALUES (" + ", ".join(["%s"] * 12) + ")",
                (day, *range(offset + 2, offset + 13)),
            )
    return postgres_settings


@pytest.fixture
def postgres(seeded_postgres, monkeypatch):
    monkeypatch.setenv(
        "AIRFLOW_CONN_OTTERWORKS_POSTGRES",
        f"postgresql://postgres:fixture@127.0.0.1:{seeded_postgres['port']}/postgres",
    )
    return seeded_postgres


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("AIRFLOW_CONN_AWS_DEFAULT", "aws://")
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


def partition_key(day):
    parsed = date.fromisoformat(day)
    return f"{PREFIX}/year={parsed:%Y}/month={parsed:%m}/day={parsed:%d}/top_users.jsonl.gz"


def seed_partition(s3, day, rows=()):
    payload = "".join(json.dumps(row) + "\n" for row in rows)
    s3.put_object(Bucket=BUCKET, Key=partition_key(day), Body=gzip.compress(payload.encode()))


def seed_window(s3, users=False):
    for offset in range(30):
        day = (NOW.date() - timedelta(days=offset)).isoformat()
        rows = []
        if users and offset < 6:
            rows = [
                {"user_id": f"user-{offset}-{i}", "total": 1, "actions": {"edit": 1}}
                for i in range(99)
            ]
            rows.insert(0, {"user_id": "repeat", "total": 2, "actions": {"edit": 2}})
        seed_partition(s3, day, rows)


def report_objects(s3):
    entries = s3.list_objects_v2(Bucket=BUCKET, Prefix=f"{REPORTS}/").get("Contents", [])
    return {
        entry["Key"]: s3.get_object(Bucket=BUCKET, Key=entry["Key"])["Body"].read()
        for entry in entries
    }


def run_legacy(monkeypatch, postgres):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    class FixtureConfig(configparser.ConfigParser):
        def read(self, filenames, encoding=None):
            assert filenames == "/opt/etl/config.ini"
            self.read_dict(
                {
                    "aws": {
                        "access_key": "testing",
                        "secret_key": "testing",
                        "region": "us-east-1",
                    },
                    "database": {**postgres, "database": postgres["dbname"]},
                    "s3": {"data_lake_bucket": BUCKET},
                }
            )

    with monkeypatch.context() as legacy:
        legacy.setattr(configparser, "ConfigParser", FixtureConfig)
        legacy.setattr("datetime.datetime", FixedDateTime)
        runpy.run_path(str(LEGACY_SCRIPTS_DIR / "user_activity_daily.py"), run_name="__main__")


def run_airflow_tasks(monkeypatch):
    flow = activity.otterworks_user_activity_report()
    monkeypatch.setattr(activity, "utc_now_iso", NOW.isoformat)
    monkeypatch.setattr(
        activity,
        "get_variable",
        {"otterworks_data_lake_bucket": BUCKET, "otterworks_analytics_prefix": PREFIX}.__getitem__,
    )
    context = {"params": {"report_date": None}, "data_interval_end": NOW}

    def run(name, *args, **kwargs):
        return flow.get_task(name).python_callable(*args, **kwargs)

    daily = run("query_analytics_aggregates", **context)
    users = run("query_per_user_activity", **context)
    report = run("generate_user_reports", daily, users, **context)
    return run("store_reports_to_s3", report)


def test_cron_airflow_parity_and_idempotent_rerun(s3, postgres, monkeypatch):
    seed_window(s3, users=True)
    seed_partition(s3, "2024-02-06", [{"user_id": "outside-s3-window", "total": 999}])
    run_legacy(monkeypatch, postgres)
    legacy = report_objects(s3)
    assert set(legacy) == {DAILY_KEY, USERS_KEY, LATEST_KEY}
    for key in legacy:
        s3.delete_object(Bucket=BUCKET, Key=key)

    assert run_airflow_tasks(monkeypatch) == [DAILY_KEY, USERS_KEY, LATEST_KEY]
    airflow = report_objects(s3)
    assert airflow == legacy
    report = json.loads(airflow[DAILY_KEY])
    users = [json.loads(line) for line in airflow[USERS_KEY].splitlines()]
    assert users == report["user_summaries"]
    assert len(users) == 500
    assert len(report["top_users"]) == 20
    days = [row["report_date"] for row in report["daily_summaries"]]
    assert (len(days), days[0], days[-1]) == (31, "2024-02-06", DATE)
    assert len({user["user_id"] for user in users}) == 500
    run_airflow_tasks(monkeypatch)
    assert report_objects(s3) == airflow
    print("Parity: 31 daily rows, 500 user rows, 20 top-user rows; 3 objects byte-for-byte.")
    print("Idempotent rerun: same 3 keys and bytes; no duplicate user rows.")


@pytest.mark.parametrize(
    "body",
    [None, b"", b"not gzip", gzip.compress(b'{"user_id":"good"}\ninvalid-json')],
    ids=["missing", "empty-object", "bad-gzip", "bad-json"],
)
def test_bad_partition_fails_before_publication(s3, postgres, monkeypatch, body):
    seed_window(s3)
    day = "2024-02-07"
    key = partition_key(day)
    if body is None:
        s3.delete_object(Bucket=BUCKET, Key=key)
    else:
        s3.put_object(Bucket=BUCKET, Key=key, Body=body)

    with pytest.raises(RuntimeError, match=f"{day}: s3://{BUCKET}/{key}"):
        run_airflow_tasks(monkeypatch)
    assert report_objects(s3) == {}
    if body is None:
        seed_partition(s3, day)
        assert run_airflow_tasks(monkeypatch) == [DAILY_KEY, LATEST_KEY]


def test_storage_read_error_names_partition(s3, monkeypatch):
    def deny_read(*args, **kwargs):
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")

    monkeypatch.setattr(S3Hook, "get_key", deny_read)
    with pytest.raises(RuntimeError, match=f"{DATE}: s3://{BUCKET}/{partition_key(DATE)}") as exc:
        activity.query_per_user_activity(DATE, BUCKET, PREFIX, S3Hook(aws_conn_id=None))
    assert isinstance(exc.value.__cause__, ClientError)


@pytest.mark.parametrize("failed_key", [DAILY_KEY, USERS_KEY, LATEST_KEY])
def test_storage_write_error_does_not_advance_latest(s3, monkeypatch, failed_key):
    s3.put_object(Bucket=BUCKET, Key=LATEST_KEY, Body=b"previous-report")
    load_bytes = S3Hook.load_bytes
    attempts = []

    def load(hook, **kwargs):
        key = kwargs["key"]
        attempts.append(key)
        if key == failed_key:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
        return load_bytes(hook, **kwargs)

    monkeypatch.setattr(S3Hook, "load_bytes", load)
    report = {"report_date": DATE, "user_summaries": [{"user_id": "one"}]}
    with pytest.raises(RuntimeError, match=f"{DATE}: s3://{BUCKET}/{failed_key}"):
        activity.store_reports_to_s3(report, BUCKET, S3Hook(aws_conn_id=None))
    assert attempts == [DAILY_KEY, USERS_KEY, LATEST_KEY][: len(attempts)]
    assert attempts[-1] == failed_key
    assert report_objects(s3)[LATEST_KEY] == b"previous-report"
