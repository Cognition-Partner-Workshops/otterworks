import base64
import importlib.util
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import live_parity
from alias_replay import build_event, make_invoker


class LiveParityTest(unittest.TestCase):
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

    @unittest.skipUnless(importlib.util.find_spec("botocore"), "install requirements-aws.txt")
    def test_single_context_run_answers_its_own_cases_including_unknown_paths(self):
        aliases = {"preferences": "arn:aws:lambda:us-east-1:123456789012:function:lp-20261130-wp-preferences:live"}
        response = {"statusCode": 404, "headers": {"Content-Type": "application/json"}, "body": "{}"}
        with patch("botocore.session.get_session") as session:
            client = session.return_value.create_client.return_value
            client.invoke.side_effect = lambda **_: {"StatusCode": 200, "ExecutedVersion": "1",
                                                     "Payload": io.BytesIO(json.dumps(response).encode())}
            invoke = make_invoker(aliases, "us-east-1", 1)
            invoke({"method": "GET", "path": "/api/preferencesx", "context": "preferences"}, "start")
            invoke({"method": "GET", "path": "/health"}, "start")
        self.assertEqual([c.kwargs["FunctionName"] for c in client.invoke.call_args_list], [aliases["preferences"]] * 2)
        with self.assertRaises(ValueError):
            make_invoker({"billing": aliases["preferences"]}, "us-east-1", 1)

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
