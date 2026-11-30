import base64
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import live_parity
import shared_db
from alias_replay import build_event, make_invoker
from replay import compare_feedback, feedback_contract_for, feedback_expectation, run_context, summary_lines


class LiveParityTest(unittest.TestCase):
    def test_private_all_context_reset_requires_drain_and_uses_one_mutation(self):
        script = Path(__file__).resolve().parents[3] / "scripts/lp-serverless.sh"
        with tempfile.TemporaryDirectory() as directory:
            scripts = Path(directory) / "scripts"
            scripts.mkdir()
            shutil.copy(script, scripts)
            parity = Path(directory) / "services/legacy-portal/parity"
            parity.mkdir(parents=True)
            shutil.copy(Path(__file__).with_name("reset-all.sql"), parity)
            calls = Path(directory) / "data-api.jsonl"
            for confirmed, count, message in (
                ("0", "0", "stop feedback submissions"),
                ("1", "1", "feedback queue is not confirmed empty"),
                ("1", None, "feedback queue is not confirmed empty"),
                ("1", "0", "rows after reset"),
            ):
                with self.subTest(confirmed=confirmed, in_flight=count):
                    attributes = {"ApproximateNumberOfMessages": "0", "ApproximateNumberOfMessagesDelayed": "0"}
                    if count is not None:
                        attributes["ApproximateNumberOfMessagesNotVisible"] = count
                    env = {**os.environ, "RUN": "lp-20260101-tt", "CTX": "all",
                           "LP_FEEDBACK_QUIESCED": confirmed, "ATTRIBUTES": json.dumps({"Attributes": attributes}),
                           "DATA_API_CALLS": str(calls)}
                    result = subprocess.run(
                        ["bash", "-c", """
                            terraform() {
                              if [[ $2 == output ]]; then
                                echo '{"feedback_event_path":{"value":{"queue_url":"local-test"}}}'
                              fi
                            }
                            aws() {
                              case "$1" in
                                sts) echo test-account ;;
                                sqs) echo "$ATTRIBUTES" ;;
                                rds-data)
                                  jq -nc --arg sql "${10}" '$sql' >> "$DATA_API_CALLS"
                                  echo '{"records":[[{"longValue":0},{"longValue":0},{"longValue":0}]]}'
                                  ;;
                                *) echo "unexpected AWS operation: $*"; return 1 ;;
                              esac
                            }
                            export -f terraform aws
                            bash "$1" reset
                        """, "test", str(scripts / script.name)], env=env, capture_output=True, text=True, check=False,
                    )
                    allowed = confirmed == "1" and count == "0"
                    self.assertEqual(result.returncode, 0 if allowed else 2, result.stdout + result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)
                    self.assertNotIn("unexpected AWS operation", result.stdout + result.stderr)
                    if not allowed:
                        self.assertFalse(calls.exists())
                    else:
                        reset, snapshot = map(json.loads, calls.read_text().splitlines())
                        self.assertEqual(reset, (parity / "reset-all.sql").read_text().rstrip())
                        self.assertTrue(snapshot.startswith("SELECT "))

    def test_shared_feedback_reset_includes_outbox_in_the_same_statement(self):
        run = "lp-20260101-tt"
        env = {"LP_SERVERLESS_RUN": run, "CLUSTER_ARN": f"arn:aws:rds:region:account:cluster:{run}",
               "SECRET_ARN": f"arn:aws:secretsmanager:region:account:secret:{run}/aurora/master-test",
               "DATABASE": "legacyportal", "AWS_REGION": "us-east-1"}
        with patch.dict(os.environ, env), patch("sys.argv", ["shared_db.py", "reset", "feedback"]), patch(
            "shared_db.get_session"
        ) as get_session:
            shared_db.main()
        execute = get_session.return_value.create_client.return_value.execute_statement
        execute.assert_called_once()
        sql = execute.call_args.kwargs["sql"]
        self.assertIn("to_regclass('feedback.submission_outbox')", sql)
        self.assertIn("TRUNCATE feedback.submission_outbox, feedback.feedback RESTART IDENTITY", sql)

    def test_feedback_replay_requires_a_202_uuid_and_never_accepts_201(self):
        case = {"method": "POST", "path": "/api/feedback",
                "body": '{"userId":"u1","rating":5,"message":"great"}'}
        recorded = {"status": 201, "mediaType": "application/json", "body": '{"id":1}'}
        expected = feedback_expectation(case, recorded, [])
        self.assertEqual(expected["status"], 202)
        accepted = {"status": 202, "mediaType": "application/json",
                    "body": '{"submissionId":"27c83c8f-b5e7-4ac8-a7c0-c44b232ef6ff"}'}
        self.assertEqual(compare_feedback(expected, accepted, False)[2], [])
        for response in (recorded, {**accepted, "body": '{"submissionId":"not-a-uuid"}'},
                         {**accepted, "body": '{"submissionId":"<uuid>"}'}):
            self.assertTrue(compare_feedback(expected, response, False)[2])

    def test_feedback_replay_requires_exact_json_media_type_for_406(self):
        recorded = {"status": 406, "mediaType": "application/xml", "body": ""}
        for method in ("GET", "POST"):
            case = {"id": "fb-406", "method": method, "path": "/api/feedback"}
            args = ("feedback", [case], {case["id"]: recorded}, "http://localhost", "full", False, 1)
            for media_type, identical in (("application/json", 1), ("application/vnd.test+json", 0)):
                with self.subTest(method=method, media_type=media_type), patch(
                    "replay.send", return_value=({**recorded, "mediaType": media_type}, 0)
                ):
                    self.assertEqual(run_context(*args)["identical"], identical)

    def test_feedback_replay_sync_is_strict_and_reported_as_legacy(self):
        case = {"id": "fb-03", "method": "POST", "path": "/api/feedback",
                "body": '{"userId":"u1","rating":5,"message":"great"}'}
        recorded = {"status": 201, "mediaType": "application/json", "body": '{"id":1}'}
        args = ("feedback", [case], {case["id"]: recorded}, "http://localhost", "full", False, 1)
        with patch("replay.send", return_value=(recorded, 0)):
            public = "https://abc123.execute-api.us-east-1.amazonaws.com/"
            legacy = run_context(*args, feedback_contract=feedback_contract_for(public, None))
            self.assertEqual(legacy["identical"], 1)
            self.assertEqual(legacy["feedbackContract"], "legacy-contract")
            self.assertIn("| feedback (legacy-contract) |", "\n".join(summary_lines("", "full", [legacy], "")))
            async_result = run_context(*args)
            self.assertEqual(async_result["feedbackContract"], "async-202")
            self.assertEqual(async_result["different"], 1)
        for response in ({**recorded, "status": 202}, {**recorded, "body": '{"id":2}'},
                         {**recorded, "mediaType": "application/vnd.feedback+json"}):
            with self.subTest(response=response), patch("replay.send", return_value=(response, 0)):
                self.assertEqual(run_context(*args, feedback_contract="sync")["different"], 1)

    def test_feedback_contract_defaults_distinguish_stock_public_api_and_async_targets(self):
        public = "https://abc123.execute-api.us-east-1.amazonaws.com"
        self.assertEqual(feedback_contract_for(public, None), "sync")
        self.assertEqual(feedback_contract_for(public, "async"), "async")
        self.assertEqual(feedback_contract_for(public + "/feedback", None), "async")
        self.assertEqual(feedback_contract_for("http://localhost:8095", None), "async")
        self.assertEqual(feedback_contract_for("http://localhost:8095", "sync"), "sync")

    def test_alias_event_routes_query_and_preserves_non_utf8_body(self):
        context, event = build_event({"method": "POST", "path": "/api/preferences/u1?a=1&a=2",
                                      "body": "café", "bodyEncoding": "latin-1",
                                      "contentType": "application/json;charset=ISO-8859-1"})
        self.assertEqual(context, "preferences")
        self.assertEqual(event["version"], "2.0")
        self.assertEqual(event["routeKey"], "ANY /api/preferences/{proxy+}")
        self.assertEqual(event["queryStringParameters"], {"a": "1,2"})
        self.assertEqual(event["pathParameters"], {"proxy": "u1"})
        self.assertTrue(event["isBase64Encoded"])
        self.assertEqual(base64.b64decode(event["body"]), "café".encode("latin-1"))
        self.assertEqual(build_event({"method": "GET", "path": "/health"})[0], "announcements")

    @unittest.skipUnless(importlib.util.find_spec("botocore"), "install requirements-aws.txt")
    def test_invokes_qualified_live_alias_and_reads_proxy_response(self):
        aliases = {ctx: f"arn:aws:lambda:us-east-1:123456789012:function:lp-20261129-cm-{ctx}:live"
                   for ctx in ("announcements", "preferences", "feedback")}
        response = {"statusCode": 201, "headers": {"Content-Type": "application/json"}, "body": "{}"}
        with patch("botocore.session.get_session") as session:
            client = session.return_value.create_client.return_value
            client.invoke.return_value = {"StatusCode": 200, "ExecutedVersion": "3",
                                          "Payload": io.BytesIO(json.dumps(response).encode())}
            invoke = make_invoker(aliases, "us-east-1", 1)
            result = invoke({"method": "POST", "path": "/api/feedback", "body": "{}"}, "start")
        args = client.invoke.call_args.kwargs
        self.assertEqual(args["FunctionName"], aliases["feedback"])
        self.assertEqual(args["InvocationType"], "RequestResponse")
        self.assertEqual(json.loads(args["Payload"])["requestContext"]["http"]["method"], "POST")
        self.assertEqual(result["identity"]["executedVersion"], "3")
        self.assertEqual((result["status"], result["mediaType"], result["body"]), (201, "application/json", "{}"))

    def test_shared_database_resets_between_paths_and_compares_each_write(self):
        args = SimpleNamespace(reset_cmd="reset", state_cmd="state", java_base="java",
                               timeout=1, strict_media_type=False)
        cases = [{"id": case, "method": "POST", "path": "/"} for case in ("first", "second")]
        response = {"status": 200, "body": "{}", "mediaType": "application/json",
                    "sentUtc": "", "elapsedMs": 0, "identity": {}}
        db, order = [], []

        def command(action, **fields):
            if action == "reset":
                order.append("reset")
                db.clear()
            return json.dumps({"feedback.feedback": db})

        def request(store, case):
            order.append(store)
            db.append({"id": len(db) + 1, "message": case["id"] if store == "java" else "drift"})
            return response

        with patch.object(live_parity, "run_cmd", side_effect=command), \
                patch.object(live_parity, "send", side_effect=lambda base, case, timeout: request(base, case)):
            result = live_parity.run_shared_context("feedback", cases, {c["id"]: response for c in cases}, args,
                                                    lambda case, _: request("lambda", case))
        self.assertEqual(order, ["reset", "java", "java", "reset", "lambda", "lambda"])
        self.assertEqual([r["problems"] for r in result["cases"]], [{"state": ["persistent state differs"]}] * 2)
        self.assertEqual(result["cases"][1]["state"]["lambda"]["feedback.feedback"][-1]["id"], 2)

    def test_state_only_normalizes_timestamp_columns(self):
        first = "2026-01-02T03:04:05.123"
        second = "2026-01-02T03:04:06"

        def snapshot(timestamp, title):
            return live_parity.normalized_state(json.dumps({
                "announcements.announcement": [{"created_at": timestamp, "title": title}],
            }))

        self.assertEqual(snapshot(first, first), snapshot(second, first))
        self.assertNotEqual(snapshot(first, first), snapshot(second, second))

    def test_late_snapshot_error_retains_responses(self):
        args = SimpleNamespace(reset_cmd="", state_cmd="", java_base="java", lambda_base="lambda",
                               timeout=1, strict_media_type=False, stage="full")
        cases = [{"id": n, "method": method, "path": "/"} for n, method in
                 (("initial", "GET"), ("write", "POST"), ("later", "GET"))]
        response = {"status": 200, "body": "{}", "mediaType": "application/json",
                    "sentUtc": "", "elapsedMs": 0, "identity": {}}
        reference = {case["id"]: response for case in cases}
        with patch.object(live_parity, "run_cmd"), patch.object(live_parity, "send", return_value=response), \
                patch.object(live_parity, "snapshots", side_effect=[{"java": {}, "lambda": {}},
                                                                  RuntimeError("snapshot failed")]):
            result = live_parity.run_context("common", cases, reference, args)
        initial, write = result["cases"]
        self.assertTrue(initial["passed"])
        self.assertEqual(write["lambda"]["status"], 200)
        self.assertFalse(write["passed"])
        self.assertIsNone(write["state"])
        self.assertEqual(result["error"], "write: snapshot failed")
