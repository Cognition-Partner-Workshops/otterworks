"""Report format and aggregation for the daily user activity job."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

LOOKBACK_DAYS = 30
REPORT_PREFIX = "reports/user-activity"

SUMMARY_COLUMNS = (
    "report_date",
    "active_users",
    "active_documents",
    "active_files",
    "total_events",
    "documents_created",
    "documents_edited",
    "comments_added",
    "files_uploaded",
    "files_shared",
    "files_deleted",
    "bytes_uploaded",
)
ACTIVITY_SUMMARY_SQL = f"""
    SELECT {", ".join(SUMMARY_COLUMNS)}
    FROM analytics_daily_summary
    WHERE report_date BETWEEN %s::date - %s::integer AND %s::date
    ORDER BY report_date
"""


def partition_dates(report_date: str) -> Iterable[str]:
    day = date.fromisoformat(report_date)
    for offset in range(LOOKBACK_DAYS):
        yield (day - timedelta(days=offset)).isoformat()


def decode_user_partition(body: bytes) -> list[dict[str, Any]]:
    if not body.startswith(b"\x1f\x8b"):
        raise ValueError("Expected a gzip analytics partition")
    rows = []
    for line in gzip.decompress(body).decode("utf-8").strip().split("\n"):
        if not line:
            continue
        row = json.loads(line)
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("user_id", "unknown"), str)
            or type(row.get("total", 0)) is not int
            or not isinstance(row.get("actions", {}), dict)
            or any(type(count) is not int for count in row.get("actions", {}).values())
        ):
            raise ValueError("Invalid per-user analytics row")
        rows.append(row)
    return rows


def summarize_users(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, Any] = {}
    for row in rows:
        uid = row.get("user_id", "unknown")
        user = totals.setdefault(
            uid, {"user_id": uid, "total_actions": 0, "active_days": 0, "actions_by_type": {}}
        )
        user["total_actions"] += row.get("total", 0)
        user["active_days"] += 1
        actions = user["actions_by_type"]
        for action, count in row.get("actions", {}).items():
            actions[action] = actions.get(action, 0) + count
    return sorted(totals.values(), key=lambda user: user["total_actions"], reverse=True)[:500]


def build_user_activity_report(
    report_date: str,
    generated_at: str,
    daily_summaries: list[dict[str, Any]],
    user_summaries: list[dict[str, Any]],
) -> dict[str, Any]:
    total_events = sum(row["total_events"] for row in daily_summaries)
    return {
        "report_type": "user_activity",
        "report_date": report_date,
        "generated_at": generated_at,
        "lookback_days": LOOKBACK_DAYS,
        "trends": {
            "total_events": total_events,
            "peak_active_users": max((row["active_users"] for row in daily_summaries), default=0),
            "avg_daily_events": round(total_events / len(daily_summaries), 2)
            if daily_summaries
            else 0,
            "reporting_days": len(daily_summaries),
        },
        "daily_summaries": daily_summaries,
        "user_summaries": user_summaries,
        "top_users": user_summaries[:20],
    }
