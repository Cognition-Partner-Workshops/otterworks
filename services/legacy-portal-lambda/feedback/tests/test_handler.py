import base64
import json
import sys
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import handler  # noqa: E402

NOW = datetime(2026, 11, 30, 5, 6, 7, 123000, tzinfo=timezone.utc)


class FakeRepository:
    def __init__(self):
        self.rows = []

    def insert(self, user_id, rating, message, created_at):
        row = {"id": len(self.rows) + 1, "userId": user_id, "rating": rating, "message": message,
               "createdAt": created_at}
        self.rows.append(row)
        return row["id"]

    def by_user(self, user_id):
        rows = [r for r in self.rows if r["userId"] == user_id]
        return sorted(rows, key=lambda r: (r["createdAt"], r["id"]), reverse=True)

    def aggregate(self):
        return len(self.rows), sum(r["rating"] for r in self.rows)


def event(method, path, query="", body=None, headers=None, b64=False):
    h = {"content-type": "application/json"} if body is not None else {}
    h.update(headers or {})
    if b64 and body is not None:
        body = base64.b64encode(body.encode()).decode()
    return {"version": "2.0", "rawPath": path, "rawQueryString": query, "headers": h, "body": body,
            "isBase64Encoded": b64, "requestContext": {"http": {"method": method, "path": path}}}


class HandlerTest(unittest.TestCase):
    def setUp(self):
        self.repo = FakeRepository()

    def call(self, *args, **kwargs):
        out = handler.handle(event(*args, **kwargs), self.repo, NOW)
        return out["statusCode"], (json.loads(out["body"]) if out["body"] else None), out["headers"]

    def submit(self, payload, **kwargs):
        return self.call("POST", "/api/feedback", body=json.dumps(payload), **kwargs)

    def test_submit_returns_201_with_java_field_order(self):
        status, body, headers = self.submit({"userId": "u1", "rating": 4, "message": "Delivery confirmed"})
        self.assertEqual(201, status)
        self.assertEqual(["id", "userId", "rating", "message", "createdAt"], list(body))
        self.assertEqual({"id": 1, "userId": "u1", "rating": 4, "message": "Delivery confirmed",
                          "createdAt": "2026-11-30T05:06:07.123Z"}, body)
        self.assertEqual("application/json", headers["Content-Type"])

    def test_validation_failures_are_boot_400s_without_writes(self):
        for payload in ({"userId": "", "rating": 3, "message": "m"}, {"userId": " ", "rating": 3, "message": "m"},
                        {"userId": "u", "rating": 0, "message": "m"}, {"userId": "u", "rating": 6, "message": "m"},
                        {"userId": "u", "message": "m"}, {"userId": "u", "rating": 3},
                        {"userId": "u" * 101, "rating": 3, "message": "m"},
                        {"userId": "u", "rating": 3, "message": "m" * 2001}, {"userId": "u", "rating": True, "message": "m"}):
            status, body, _ = self.submit(payload)
            self.assertEqual(400, status, payload)
            self.assertEqual({"timestamp": "2026-11-30T05:06:07.123+00:00", "status": 400, "error": "Bad Request",
                              "path": "/api/feedback"}, body)
        self.assertEqual([], self.repo.rows)

    def test_jackson_coercions(self):
        self.assertEqual(3, self.submit({"userId": 7, "rating": "3", "message": "m"})[1]["rating"])
        self.assertEqual("7", self.repo.rows[0]["userId"])
        self.assertEqual(4, self.submit({"userId": "u", "rating": 4.9, "message": "m", "extra": 1})[1]["rating"])

    def test_bounds_accepted(self):
        self.assertEqual(201, self.submit({"userId": "u" * 100, "rating": 1, "message": "m" * 2000})[0])
        self.assertEqual(201, self.submit({"userId": "u", "rating": 5, "message": "m"})[0])

    def test_unreadable_bodies(self):
        for body in ("", "{", "[]", "null", "\"x\""):
            self.assertEqual(400, self.call("POST", "/api/feedback", body=body)[0], body)

    def test_base64_body(self):
        body = json.dumps({"userId": "u", "rating": 2, "message": "m"})
        self.assertEqual(201, self.call("POST", "/api/feedback", body=body, b64=True)[0])

    def test_unsupported_media_type(self):
        status, body, _ = self.call("POST", "/api/feedback", body="{}", headers={"content-type": "text/plain"})
        self.assertEqual((415, "Unsupported Media Type"), (status, body["error"]))

    def test_list_for_user_newest_first(self):
        self.repo.rows = [
            {"id": 1, "userId": "u", "rating": 1, "message": "a", "createdAt": datetime(2026, 8, 1, tzinfo=timezone.utc)},
            {"id": 2, "userId": "v", "rating": 2, "message": "b", "createdAt": datetime(2026, 8, 2, tzinfo=timezone.utc)},
            {"id": 3, "userId": "u", "rating": 3, "message": "c",
             "createdAt": datetime(2026, 8, 3, 0, 0, 0, 120500, tzinfo=timezone.utc)},
        ]
        status, body, _ = self.call("GET", "/api/feedback", query="userId=u")
        self.assertEqual(200, status)
        self.assertEqual([3, 1], [r["id"] for r in body])
        self.assertEqual(["2026-08-03T00:00:00.120500Z", "2026-08-01T00:00:00Z"], [r["createdAt"] for r in body])

    def test_list_query_decoding_and_missing_param(self):
        self.submit({"userId": "a b+c", "rating": 3, "message": "m"})
        self.assertEqual(1, len(self.call("GET", "/api/feedback", query="userId=a+b%2Bc")[1]))
        self.assertEqual([], self.call("GET", "/api/feedback", query="userId=")[1])
        status, body, _ = self.call("GET", "/api/feedback")
        self.assertEqual((400, "Bad Request"), (status, body["error"]))

    def test_average_rating(self):
        self.assertEqual({"averageRating": 0.0}, self.call("GET", "/api/feedback/average-rating")[1])
        self.submit({"userId": "u", "rating": 4, "message": "m"})
        self.submit({"userId": "u", "rating": 1, "message": "m"})
        out = handler.handle(event("GET", "/api/feedback/average-rating"), self.repo, NOW)
        self.assertEqual('{"averageRating":2.5}', out["body"])

    def test_unknown_path_and_method(self):
        status, body, _ = self.call("GET", "/api/feedback/nope")
        self.assertEqual((404, "Not Found", "/api/feedback/nope"), (status, body["error"], body["path"]))
        status, body, headers = self.call("DELETE", "/api/feedback")
        self.assertEqual((405, "GET, POST"), (status, headers["Allow"]))

    def test_not_acceptable(self):
        out = handler.handle(event("GET", "/api/feedback/average-rating", headers={"accept": "text/html"}), self.repo, NOW)
        self.assertEqual((406, ""), (out["statusCode"], out["body"]))

    def test_fail_reads_breaks_only_gets(self):
        with unittest.mock.patch.dict("os.environ", {"FAIL_READS": "1"}):
            self.assertEqual(500, self.call("GET", "/api/feedback/average-rating")[0])
            self.assertEqual(201, self.submit({"userId": "u", "rating": 3, "message": "m"})[0])

    def test_iso_instant_matches_java(self):
        self.assertEqual("2026-08-01T00:00:00Z", handler.iso_instant(datetime(2026, 8, 1, tzinfo=timezone.utc)))
        self.assertEqual("2026-08-01T00:00:00.100Z",
                         handler.iso_instant(datetime(2026, 8, 1, 0, 0, 0, 100000, tzinfo=timezone.utc)))

    def test_parse_db_timestamp(self):
        self.assertEqual(datetime(2026, 8, 1, 0, 1, tzinfo=timezone.utc), handler.parse_db_timestamp("2026-08-01 00:01:00"))
        self.assertEqual(120000, handler.parse_db_timestamp("2026-08-01 00:01:00.12").microsecond)

    def test_data_api_statements(self):
        calls = []

        class Client:
            def execute_statement(self, **kw):
                calls.append(kw)
                if kw["sql"] == handler.INSERT_SQL:
                    return {"records": [[{"longValue": 9}]]}
                if kw["sql"] == handler.AGGREGATE_SQL:
                    return {"records": [[{"longValue": 2}, {"longValue": 7}]]}
                return {"records": [[{"longValue": 9}, {"stringValue": "2026-08-01 00:00:00"}, {"stringValue": "m"},
                                     {"longValue": 3}, {"stringValue": "u"}]]}

        repo = handler.DataApiRepository(Client())
        self.assertEqual(9, repo.insert("u", 3, "m", NOW))
        self.assertEqual({"name": "createdAt", "value": {"stringValue": "2026-11-30 05:06:07.123000"},
                          "typeHint": "TIMESTAMP"}, calls[0]["parameters"][0])
        self.assertEqual("u", repo.by_user("u")[0]["userId"])
        self.assertEqual((2, 7), repo.aggregate())


if __name__ == "__main__":
    unittest.main()
