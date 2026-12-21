import json
import os
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from ops_replay import AS_OF, history, replay


class CronAlertTest(unittest.TestCase):
    def setUp(self):
        workdir = TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.etl = Path(workdir.name)
        self.source = Path(__file__).resolve().parent
        copyfile(self.source / "run_with_alert.sh", self.etl / "run_with_alert.sh")
        runner = self.etl / "run.sh"
        runner.write_text('#!/bin/bash\necho "private job output"\nexit "$JOB_STATUS"\n')
        runner.chmod(0o700)
        self.posts = []
        self.response_status = 200
        test = self

        class Webhook(BaseHTTPRequestHandler):
            def do_POST(self):
                test.posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(test.response_status)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Webhook)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.webhook = f"http://127.0.0.1:{server.server_port}/webhook"
        (self.etl / ".env").write_text(f"SLACK_WEBHOOK_URL={self.webhook}\n")

    def run_job(self, job, status):
        env = dict(os.environ, JOB_STATUS=str(status))
        env.pop("SLACK_WEBHOOK_URL", None)
        return subprocess.run(
            ["bash", str(self.etl / "run_with_alert.sh"), job],
            env=env, capture_output=True, text=True, timeout=10,
        )

    def test_cron_routes_only_jobs_that_are_not_frozen(self):
        entries = [line.split() for line in (self.source / "crontab").read_text().splitlines()
                   if line and not line.startswith("#")]
        self.assertEqual({entry[6]: entry[5] for entry in entries}, {
            "analytics_daily.py": "/opt/etl/run_with_alert.sh",
            "audit_archive_weekly.py": "/opt/etl/run.sh",
            "search_reindex_weekly.py": "/opt/etl/run_with_alert.sh",
            "storage_cleanup_daily.py": "/opt/etl/run_with_alert.sh",
            "user_activity_daily.py": "/opt/etl/run_with_alert.sh",
        })
        for entry in entries:
            if entry[5].endswith("run_with_alert.sh"):
                job = entry[6]
                with self.subTest(job=job):
                    result = self.run_job(job, 7)
                    self.assertEqual(result.returncode, 7)
                    self.assertIn("private job output", result.stdout)
                    self.assertEqual(self.posts.pop(), {
                        "text": f"OtterWorks ETL: {job} failed (exit 7). See the local cron log for details.",
                    })
                    self.assertEqual(self.posts, [])

    def test_success_does_not_post(self):
        self.assertEqual(self.run_job("analytics_daily.py", 0).returncode, 0)
        self.assertEqual(self.posts, [])

    def test_webhook_failure_does_not_mask_job_failure(self):
        self.response_status = 503
        result = self.run_job("analytics_daily.py", 7)
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stderr, "ETL alert delivery failed for analytics_daily.py\n")
        self.assertEqual(len(self.posts), 1)

    def test_missing_webhook_does_not_mask_job_failure(self):
        (self.etl / ".env").unlink()
        result = self.run_job("analytics_daily.py", 7)
        self.assertEqual(result.returncode, 7)
        self.assertIn("SLACK_WEBHOOK_URL is unset", result.stderr)
        self.assertEqual(self.posts, [])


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
