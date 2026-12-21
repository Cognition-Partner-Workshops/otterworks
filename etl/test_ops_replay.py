import unittest

from ops_replay import AS_OF, GIB, history, replay


class OpsReplayTest(unittest.TestCase):
    def test_run_history_includes_all_scheduled_jobs(self):
        runs = list(history(AS_OF))
        self.assertEqual(len(runs), 69)
        self.assertEqual(runs[0]["started_at"][:10], "2026-12-01")
        self.assertEqual(runs[-1]["started_at"][:10], AS_OF.isoformat())
        self.assertEqual(len({run["job"] for run in runs}), 5)

    def test_healthy_analytics_reaches_warehouse_and_lake(self):
        result = replay("analytics_daily", healthy=True)
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["warehouse_committed"])
        self.assertEqual(result["report"]["summary"]["total_events"], 1)

    def test_healthy_storage_copies_and_removes_object(self):
        result = replay("storage_cleanup_daily", healthy=True)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["objects_removed"], 1)
        self.assertEqual(result["report"]["cleanup"]["objects_quarantined"], 1)

    def test_analytics_preserves_lake_report_but_fails_on_warehouse_schema_error(self):
        result = replay("analytics_daily", healthy=False)
        self.assertEqual(result["exit_code"], 1)
        self.assertFalse(result["warehouse_committed"])
        self.assertEqual(result["report"]["summary"]["bytes_uploaded"], 381404)

    def test_empty_analytics_does_not_report_success(self):
        result = replay("analytics_daily", healthy=True, empty_analytics=True)
        self.assertEqual(result["exit_code"], 1)
        self.assertFalse(result["warehouse_committed"])
        self.assertNotIn("report", result)

    def test_storage_does_not_credit_a_failed_copy(self):
        result = replay("storage_cleanup_daily", healthy=False)
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual(result["objects_removed"], 0)
        self.assertEqual(result["report"]["cleanup"]["objects_failed"], 1)
        self.assertEqual(result["report"]["cleanup"]["quarantine_bytes_written"], 0)
        self.assertEqual(result["report"]["orphans"]["orphaned_bytes"], GIB)
        self.assertEqual(result["report"]["savings"]["storage_freed_gb"], 0)

    def test_storage_distinguishes_a_failed_delete_from_a_completed_move(self):
        result = replay("storage_cleanup_daily", healthy=True, storage_delete_failure=True)
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual(result["objects_removed"], 0)
        self.assertEqual(result["report"]["cleanup"]["quarantine_bytes_written"], GIB)
        self.assertEqual(result["report"]["savings"]["storage_freed_gb"], 0)

    def test_storage_does_not_claim_net_savings_when_quarantine_keeps_the_bytes(self):
        result = replay("storage_cleanup_daily", healthy=True)
        self.assertEqual(result["report"]["cleanup"]["quarantine_bytes_written"], GIB)
        self.assertEqual(result["report"]["savings"]["storage_freed_gb"], 1)
        self.assertEqual(result["report"]["savings"]["estimated_monthly_savings_usd"], 0)

    def test_user_activity_requires_today_in_warehouse_and_lake(self):
        for healthy, lake_missing in [(False, False), (True, True)]:
            with self.subTest(healthy=healthy, lake_missing=lake_missing):
                result = replay("user_activity_daily", healthy=healthy, activity_lake_missing=lake_missing)
                self.assertEqual(result["exit_code"], 1)
                self.assertNotIn("report", result)

    def test_fresh_user_activity_uses_the_configured_analytics_prefix(self):
        result = replay("user_activity_daily", healthy=True)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["report"]["top_users"][0]["total_actions"], 1)

    def test_archive_retries_transient_upload_timeout(self):
        result = replay("audit_archive_weekly", healthy=False)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["archive_upload_attempts"], 2)
        self.assertEqual(result["source_deletes"], 1)
        self.assertEqual(result["report"]["results"]["events_archived"], 1)

    def test_archive_never_deletes_source_when_upload_exhausts_retries(self):
        result = replay("audit_archive_weekly", healthy=False, audit_timeouts=3)
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual(result["archive_upload_attempts"], 3)
        self.assertEqual(result["source_deletes"], 0)
        self.assertNotIn("report", result)
