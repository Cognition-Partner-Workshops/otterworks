import unittest

from ops_replay import AS_OF, history, replay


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
