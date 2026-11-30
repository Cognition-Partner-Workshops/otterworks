import base64
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import handler


def invoke(method, target, *, accept="application/json", body=None, content_type=None, encoded=False):
    target = urlsplit(target)
    headers = {"Accept": accept}
    if content_type:
        headers["Content-Type"] = content_type
    return handler.handler({
        "version": "2.0", "rawPath": target.path, "rawQueryString": target.query,
        "requestContext": {"http": {"method": method, "path": target.path}},
        "headers": headers, "body": body, "isBase64Encoded": encoded,
    }, None)


class HandlerTest(unittest.TestCase):
    row = {"id": 12, "title": "Otter", "body": "News", "published": False,
           "created_at": "2026-08-01 00:00:00.000123"}

    def setUp(self):
        self.api = self.enterContext(patch.object(handler, "data_api"))().execute_statement
        self.enterContext(patch.dict(handler.os.environ, {"DB_NAME": "legacyportal", "CLUSTER_ARN": "cluster",
                                                          "SECRET_ARN": "secret"}))

    def rows(self, *rows):
        return {"records": [[{field: row[key]} for key, field in handler.FIELDS.items()] for row in rows]}

    def test_get_and_not_found_use_bound_signed_long(self):
        self.api.side_effect = [self.rows(self.row), self.rows()]
        response = invoke("GET", "/api/announcements/%2B012")
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(json.loads(response["body"]), {
            "id": 12, "title": "Otter", "body": "News", "published": False,
            "createdAt": "2026-08-01T00:00:00.000123Z",
        })
        missing = invoke("GET", "/api/announcements/-0")
        self.assertEqual(missing["statusCode"], 404)
        self.assertEqual(json.loads(missing["body"]), {"error": "Not Found", "message": "announcement 0 not found"})
        self.assertEqual([call.kwargs["parameters"] for call in self.api.call_args_list], [
            [{"name": "id", "value": {"longValue": 12}}],
            [{"name": "id", "value": {"longValue": 0}}],
        ])

    def test_list_queries_match_java_filters_and_order(self):
        newer = dict(self.row, id=13, published=True, created_at="2026-08-02 00:00:00")
        older = dict(self.row, published=True)
        self.api.side_effect = [{"formattedRecords": json.dumps([newer, older])}, self.rows(self.row, newer)]
        for path, expected in [("", [13, 12]), ("?publishedOnly=off", [12, 13])]:
            response = invoke("GET", "/api/announcements" + path)
            self.assertEqual([row["id"] for row in json.loads(response["body"])], expected)
        self.assertIn("WHERE published = true ORDER BY created_at DESC", self.api.call_args_list[0].kwargs["sql"])
        self.assertNotIn("WHERE", self.api.call_args_list[1].kwargs["sql"])
        self.assertEqual(self.api.call_args.kwargs["formatRecordsAs"], "JSON")

    def test_create_binds_latin1_and_ignores_unknown_fields(self):
        self.api.return_value = self.rows(dict(self.row, title="café", published=True))
        body = base64.b64encode(b'{"title":"caf\xe9","body":"News","published":"true","unknown":1}').decode()
        response = invoke("POST", "/api/announcements", body=body, encoded=True,
                          content_type="application/json;charset=ISO-8859-1")
        self.assertEqual(response["statusCode"], 201)
        self.assertEqual(json.loads(response["body"])["title"], "café")
        params = {p["name"]: p["value"] for p in self.api.call_args.kwargs["parameters"]}
        self.assertEqual(params["title"], {"stringValue": "café"})
        self.assertEqual(params["published"], {"booleanValue": True})
        self.assertEqual(set(params), {"title", "body", "published", "created_at"})

    def test_publish_changes_published_and_preserves_instant(self):
        self.api.side_effect = [self.rows(self.row), {}, self.rows(dict(self.row, published=True))]
        url = "/api/announcements/12/publish"
        first = invoke("POST", url)
        second = invoke("POST", url)
        self.assertEqual(first, second)
        self.assertIs(json.loads(first["body"])["published"], True)
        self.assertEqual(json.loads(first["body"])["createdAt"], "2026-08-01T00:00:00.000123Z")
        self.assertEqual([call.kwargs["sql"] for call in self.api.call_args_list],
                         [handler.BY_ID, handler.PUBLISH_SQL, handler.BY_ID])

    def test_invalid_inputs_do_not_write_or_query(self):
        path = "/api/announcements"
        for invalid in ("", "{", "null", '{"title":"  ","body":"news"}',
                        json.dumps({"title": "🦦" * 101, "body": "news"})):
            response = invoke("POST", path, body=invalid, content_type="application/json")
            self.assertEqual(response["statusCode"], 400)
            self.assertEqual(json.loads(response["body"])["path"], path)
        self.assertEqual(invoke("POST", path, body="x", content_type="text/plain")["statusCode"], 415)
        for target, message in [
            (path + "/9223372036854775808", 'For input string: "9223372036854775808"'),
            (path + "?publishedOnly=invalid", "Invalid boolean value [invalid]"),
        ]:
            response = invoke("GET", target)
            self.assertEqual(response["statusCode"], 400)
            self.assertEqual(json.loads(response["body"])["message"], message)
        self.api.assert_not_called()

    def test_common_media_and_unknown_paths(self):
        self.assertEqual(invoke("GET", "/health", accept="application/xml")["statusCode"], 406)
        self.assertEqual(invoke("GET", "/health", accept="text/html,*/*;q=0.8")["headers"],
                         {"content-type": "application/json"})
        self.assertEqual(invoke("GET", "/actuator/health", accept="*/*")["headers"],
                         {"content-type": handler.ACTUATOR})
        self.assertEqual(json.loads(invoke("GET", "/actuator/health/readiness")["body"]), {"status": "UP"})
        missing = invoke("GET", "/HEALTH")
        self.assertEqual(missing["statusCode"], 404)
        self.assertEqual(json.loads(missing["body"])["path"], "/HEALTH")
        self.assertEqual(invoke("GET", "/actuator/health/db")["body"], "")
        html = invoke("GET", "/not-a-mapping", accept="text/html")
        self.assertEqual(html["headers"], {"content-type": "text/html;charset=UTF-8"})
        self.assertIn("type=Not Found, status=404", html["body"])
        self.api.assert_not_called()

    def test_method_error_and_options_headers(self):
        path = "/api/announcements"
        self.assertEqual(invoke("PUT", path)["headers"], {"allow": "GET, POST", "content-type": "application/json"})
        self.assertEqual(invoke("OPTIONS", path)["headers"], {"allow": "GET,HEAD,POST,OPTIONS"})
        self.assertEqual(invoke("POST", path, content_type="text/plain")["headers"]["accept"],
                         "application/json, application/*+json")
        self.api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
