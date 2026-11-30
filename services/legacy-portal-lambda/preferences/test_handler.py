import base64
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError

import handler


def event(method="GET", path="/api/preferences/alice", body=None, **headers):
    return {"version": "2.0", "rawPath": path, "requestContext": {"http": {"method": method, "path": path}},
            "headers": {"accept": "application/json", **headers}, "body": body}


class HandlerTest(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.db.execute_statement.return_value = {"records": []}
        env = patch.dict(os.environ, {"CLUSTER_ARN": "cluster", "SECRET_ARN": "secret", "DB_NAME": "legacyportal"})
        client = patch.object(handler, "data_api", return_value=self.db)
        for patcher in (env, client):
            patcher.start()
            self.addCleanup(patcher.stop)

    def assert_error(self, result, status, error, path):
        self.assertEqual(result["statusCode"], status)
        self.assertEqual(result["headers"]["content-type"], "application/json")
        body = json.loads(result["body"])
        self.assertEqual(list(body), ["timestamp", "status", "error", "path"])
        self.assertRegex(body.pop("timestamp"), r"^\d{4}-\d\d-\d\dT.*\.\d{3}\+00:00$")
        self.assertEqual(body, {"status": status, "error": error, "path": path})

    def test_read_missing_returns_defaults_without_writing(self):
        result = handler.handler(event(path="/api/preferences/a%2Bb"), None)
        self.assertEqual(result, {"statusCode": 200, "headers": {"content-type": "application/json"},
                                  "body": '{"userId":"a+b","theme":"light","locale":"en-US","emailNotifications":true}'})
        self.db.execute_statement.assert_called_once_with(
            resourceArn="cluster", secretArn="secret", database="legacyportal",
            sql=handler.SELECT, parameters=[{"name": "u", "value": {"stringValue": "a+b"}}])

    def test_read_stored_row(self):
        self.db.execute_statement.return_value = {"records": [[
            {"stringValue": "alice"}, {"stringValue": "dark"}, {"stringValue": "fr-FR"}, {"booleanValue": False},
        ]]}
        result = handler.handler(event(), None)
        self.assertEqual(result["body"],
                         '{"userId":"alice","theme":"dark","locale":"fr-FR","emailNotifications":false}')

    def test_put_upserts_with_bound_values_and_primitive_boolean_default(self):
        body = base64.b64encode(json.dumps({"theme": "it's dark", "locale": "fr-FR", "ignored": 1}).encode()).decode()
        request = event("PUT", body=body, **{"content-type": "application/json; charset=utf-8"})
        request["isBase64Encoded"] = True
        result = handler.handler(request, None)
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(result["body"],
                         """{"userId":"alice","theme":"it's dark","locale":"fr-FR","emailNotifications":false}""")
        self.db.execute_statement.assert_called_once_with(
            resourceArn="cluster", secretArn="secret", database="legacyportal", sql=handler.UPSERT, parameters=[
                {"name": "u", "value": {"stringValue": "alice"}},
                {"name": "t", "value": {"stringValue": "it's dark"}},
                {"name": "l", "value": {"stringValue": "fr-FR"}},
                {"name": "e", "value": {"booleanValue": False}},
            ])

    def test_put_rejects_invalid_payloads_without_writing(self):
        for body in ("", "{", "null", "[]", "{}", '{"theme":"dark","locale":" "}',
                     '{"theme":" ","locale":"en-US"}', '{"theme":"dark","locale":"en-US","emailNotifications":"no"}',
                     json.dumps({"theme": "🙂" * 11, "locale": "en-US"})):
            with self.subTest(body=body):
                result = handler.handler(event("PUT", body=body, **{"content-type": "application/json"}), None)
                self.assert_error(result, 400, "Bad Request", "/api/preferences/alice")
        self.db.execute_statement.assert_not_called()

    def test_jackson_reads_the_first_json_value(self):
        body = '{"theme":"dark","locale":"en-US","emailNotifications":true}{}'
        result = handler.handler(event("PUT", body=body, **{"content-type": "application/json"}), None)
        self.assertEqual(result["statusCode"], 200)
        self.db.execute_statement.assert_called_once()

    def test_missing_route_and_unsupported_content_type(self):
        for path in ("/api/preferences", "/api/preferences/", "/api/preferences/alice/locale", "/health"):
            with self.subTest(path=path):
                self.assert_error(handler.handler(event(path=path), None), 404, "Not Found", path)
        result = handler.handler(event("PUT", body="text", **{"content-type": "text/plain"}), None)
        self.assert_error(result, 415, "Unsupported Media Type", "/api/preferences/alice")
        self.assertEqual(result["headers"]["accept"], "application/json, application/*+json")
        self.db.execute_statement.assert_not_called()

    def test_html_error_negotiation_does_not_change_success_media_type(self):
        result = handler.handler(event(path="/api/preferences", accept="text/html,application/json"), None)
        self.assertEqual(result["statusCode"], 404)
        self.assertEqual(result["headers"]["content-type"], "text/html;charset=UTF-8")
        self.assertIn("There was an unexpected error (type=Not Found, status=404).", result["body"])
        result = handler.handler(event(accept="text/html,application/json"), None)
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(result["headers"]["content-type"], "application/json")

    def test_data_api_errors_return_spring_error_envelope(self):
        self.db.execute_statement.side_effect = ClientError(
            {"Error": {"Code": "DatabaseErrorException", "Message": "internal SQL detail"}}, "ExecuteStatement")
        with self.assertLogs(handler.LOG, "ERROR"):
            result = handler.handler(event(), None)
        self.assert_error(result, 500, "Internal Server Error", "/api/preferences/alice")

    def test_terraform_exposes_only_controller_mappings(self):
        root = Path(__file__).resolve().parents[3]
        config = root / "infrastructure/terraform/legacy-portal-serverless/contexts/preferences.json"
        self.assertEqual(json.loads(config.read_text()), {"preferences": {
            "schema": "user_preferences", "route_prefix": "/api/preferences",
            "routes": ["GET /api/preferences/{userId}", "PUT /api/preferences/{userId}"],
        }})


if __name__ == "__main__":
    unittest.main()
