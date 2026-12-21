"""Generate the daily user activity report from PostgreSQL and analytics partitions."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from airflow.providers.amazon.aws.hooks.s3 import S3Hook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import dag, task

from otterworks.analytics_transforms import top_users_key
from otterworks.common import (
    AWS_CONN_ID,
    DEFAULT_ARGS,
    POSTGRES_CONN_ID,
    get_logger,
    get_variable,
    resolve_report_date,
    utc_now_iso,
)
from otterworks.user_activity_transforms import (
    ACTIVITY_SUMMARY_SQL,
    LOOKBACK_DAYS,
    REPORT_PREFIX,
    SUMMARY_COLUMNS,
    build_user_activity_report,
    decode_user_partition,
    partition_dates,
    summarize_users,
)

log = get_logger(__name__)


def query_analytics_aggregates(
    report_date: str, postgres_hook: PostgresHook
) -> list[dict[str, Any]]:
    rows = postgres_hook.get_records(
        ACTIVITY_SUMMARY_SQL, parameters=(report_date, LOOKBACK_DAYS, report_date)
    )
    summaries = []
    for day, *values in rows:
        summaries.append(dict(zip(SUMMARY_COLUMNS, (day.isoformat(), *values), strict=True)))
    log.info("analytics_summary_read report_date=%s rows=%d", report_date, len(summaries))
    return summaries


def query_per_user_activity(
    report_date: str, bucket: str, analytics_prefix: str, s3_hook: S3Hook
) -> list[dict[str, Any]]:
    def read_rows() -> Iterator[dict[str, Any]]:
        for day in partition_dates(report_date):
            key = top_users_key(analytics_prefix, day)
            try:
                with s3_hook.get_key(key, bucket_name=bucket).get()["Body"] as body:
                    rows = decode_user_partition(body.read())
            except Exception as exc:
                raise RuntimeError(
                    f"Could not read activity partition for {day}: s3://{bucket}/{key}"
                ) from exc
            yield from rows

    users = summarize_users(read_rows())
    log.info("activity_partitions_read report_date=%s users=%d", report_date, len(users))
    return users


def store_reports_to_s3(report: dict[str, Any], bucket: str, s3_hook: S3Hook) -> list[str]:
    report_date = report["report_date"]
    body = json.dumps(report, indent=2, default=str).encode("utf-8")
    uploads = [(f"{REPORT_PREFIX}/{report_date}/activity_report.json", body)]
    if users := report["user_summaries"]:
        lines = "".join(json.dumps(user, default=str) + "\n" for user in users)
        uploads.append(
            (f"{REPORT_PREFIX}/{report_date}/user_summaries.jsonl", lines.encode("utf-8"))
        )
    uploads.append((f"{REPORT_PREFIX}/latest/activity_report.json", body))
    for key, payload in uploads:
        try:
            s3_hook.load_bytes(bytes_data=payload, key=key, bucket_name=bucket, replace=True)
        except Exception as exc:
            raise RuntimeError(
                f"Could not store activity report for {report_date}: s3://{bucket}/{key}"
            ) from exc
        log.info("activity_report_written report_date=%s dest=s3://%s/%s", report_date, bucket, key)
    return [key for key, _ in uploads]


@dag(
    dag_id="otterworks_user_activity_report",
    description="Generate daily user activity reports (05:00 UTC)",
    schedule="0 5 * * *",
    start_date=datetime(2024, 1, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    default_args=DEFAULT_ARGS,
    params={"report_date": None},
    tags=["otterworks", "etl", "analytics"],
    doc_md=__doc__,
)
def otterworks_user_activity_report():
    @task(task_id="query_analytics_aggregates")
    def query_analytics_aggregates_task(**context) -> list[dict[str, Any]]:
        return query_analytics_aggregates(
            resolve_report_date(context), PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
        )

    @task(task_id="query_per_user_activity")
    def query_per_user_activity_task(**context) -> list[dict[str, Any]]:
        return query_per_user_activity(
            resolve_report_date(context),
            get_variable("otterworks_data_lake_bucket"),
            get_variable("otterworks_analytics_prefix"),
            S3Hook(aws_conn_id=AWS_CONN_ID),
        )

    @task
    def generate_user_reports(
        daily_summaries: list[dict[str, Any]], user_summaries: list[dict[str, Any]], **context
    ) -> dict[str, Any]:
        return build_user_activity_report(
            resolve_report_date(context), utc_now_iso(), daily_summaries, user_summaries
        )

    @task(task_id="store_reports_to_s3")
    def store_reports_to_s3_task(report: dict[str, Any]) -> list[str]:
        return store_reports_to_s3(
            report, get_variable("otterworks_data_lake_bucket"), S3Hook(aws_conn_id=AWS_CONN_ID)
        )

    store_reports_to_s3_task(
        generate_user_reports(query_analytics_aggregates_task(), query_per_user_activity_task())
    )


otterworks_user_activity_report()
