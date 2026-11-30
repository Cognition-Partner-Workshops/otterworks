from datetime import datetime, timezone
import json
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from replay import ANNOUNCEMENTS, compare, execute, private_stage_sender, sigv4_headers


def response(status, body):
    return {"status": status, "mediaType": "application/json", "body": body}


class ReplayTest(unittest.TestCase):
    bases = {"java": "java-url", "lambda": "lambda-url"}
    stores = {"java": "java-db", "lambda": "lambda-db"}
    read = {"id": "get", "context": "announcements", "path": "/api/announcements/1", "method": "GET"}
    write = {"id": "publish", "context": "announcements", "path": "/api/announcements/1/publish", "method": "POST"}
    common = {"id": "health", "context": "common", "path": "/health", "method": "GET"}
    hold = {"id": "other", "context": "feedback", "path": "/api/feedback", "method": "POST"}

    def test_preserves_order_and_ignores_unowned_cases(self):
        send = Mock(return_value=response(200, "{}"))
        state = Mock(return_value={ANNOUNCEMENTS: {"count": 1, "sha256": "same"}})
        report = execute([self.common, self.hold, self.write, self.read], self.bases, self.stores, send, state)
        self.assertEqual([row["id"] for row in report["results"]], ["health", "publish", "get"])
        self.assertEqual(report["counts"]["announcements"]["api"],
                         {"selected": 2, "passed": 2, "failed": 0, "unrun": 0})
        self.assertEqual(report["counts"]["announcements"]["storedData"],
                         {"selected": 1, "passed": 1, "failed": 0, "unrun": 0})
        self.assertEqual(report["counts"]["common"]["storedData"]["selected"], 0)
        self.assertEqual(state.call_count, 4)
        self.assertEqual(send.call_count, 6)

    def test_unequal_seed_leaves_every_assertion_unrun(self):
        send = Mock()
        state = Mock(side_effect=[{"count": 1}, {"count": 2}])
        report = execute([self.read, self.write], self.bases, self.stores, send, state)
        self.assertFalse(report["startingState"]["equal"])
        self.assertEqual(report["counts"]["announcements"]["api"]["unrun"], 2)
        self.assertEqual(report["counts"]["announcements"]["storedData"]["unrun"], 1)
        send.assert_not_called()

    def test_api_and_stored_data_fail_independently(self):
        send = Mock(side_effect=[response(200, "{}"), response(200, "{}"),
                                 response(404, "{}"), response(405, "{}")])
        state = Mock(side_effect=[{"count": 1}, {"count": 1}, {"count": 2}, {"count": 3}])
        report = execute([self.write, self.read], self.bases, self.stores, send, state)
        self.assertEqual(report["counts"]["announcements"]["api"]["failed"], 1)
        self.assertEqual(report["counts"]["announcements"]["storedData"]["failed"], 1)
        self.assertEqual(report["results"][1]["apiDifferences"], ["status"])

    def test_seeded_timestamps_and_array_order_are_not_normalized_away(self):
        old = '{"id":1,"createdAt":"2026-08-01T00:00:00Z"}'
        new = '{"createdAt":"2026-08-01T00:00:01Z","id":1}'
        self.assertEqual(compare(response(200, old), response(200, new)), ["body"])
        self.assertEqual(compare(response(201, old), response(201, new)), [])
        self.assertEqual(compare(response(200, "[1,2]"), response(200, "[2,1]")), ["body"])

    def test_only_matched_created_ids_normalize_on_later_reads_and_publishes(self):
        create = {**self.write, "id": "create", "path": "/api/announcements"}
        listing = {**self.read, "id": "list", "path": "/api/announcements"}
        old = {"id": 7, "createdAt": "2026-08-01T00:00:00Z"}
        new = {**old, "createdAt": "2026-08-01T00:00:01Z"}
        seeded = {"id": 1, "createdAt": "2026-01-01T00:00:00Z"}
        send = Mock(side_effect=[response(201, json.dumps(old)), response(201, json.dumps(new)),
                                 response(200, json.dumps(old)), response(200, json.dumps(new)),
                                 response(200, json.dumps([old, seeded])), response(200, json.dumps([new, seeded])),
                                 response(200, json.dumps(old)), response(200, json.dumps(new))])
        state = Mock(return_value={ANNOUNCEMENTS: {"count": 2, "sha256": "same"}})
        report = execute([create, self.read, listing, self.write], self.bases, self.stores, send, state)
        self.assertEqual(report["counts"]["announcements"]["api"], {"selected": 4, "passed": 4, "failed": 0, "unrun": 0})
        self.assertEqual(compare(response(200, json.dumps([old, seeded])),
                                 response(200, json.dumps([seeded, new])), {7: old["createdAt"]}, {7: new["createdAt"]}), ["body"])
        self.assertEqual(compare(response(200, json.dumps(seeded)),
                                 response(200, json.dumps({**seeded, "createdAt": new["createdAt"]})),
                                 {7: old["createdAt"]}, {7: new["createdAt"]}), ["body"])

    def test_publish_must_preserve_each_targets_created_timestamp(self):
        create = {**self.write, "id": "create", "path": "/api/announcements"}
        java = {"id": 1, "createdAt": "2026-08-01T00:00:00Z"}
        target = {**java, "createdAt": "2026-08-01T00:00:01Z"}
        changed = {**java, "createdAt": "2026-08-01T00:00:02Z"}
        send = Mock(side_effect=[response(201, json.dumps(java)), response(201, json.dumps(target)),
                                 response(200, json.dumps(java)), response(200, json.dumps(java)),
                                 response(200, json.dumps(changed)), response(200, json.dumps(changed))])
        report = execute([create, self.write, self.write], self.bases, self.stores, send, Mock(return_value={}))
        self.assertEqual([row["apiDifferences"] for row in report["results"]], [[], ["body"], ["body"]])

    def test_list_must_preserve_each_targets_created_timestamp(self):
        create = {**self.write, "id": "create", "path": "/api/announcements"}
        listing = {**self.read, "id": "list", "path": "/api/announcements"}
        java = {"id": 1, "createdAt": "2026-08-01T00:00:00Z"}
        target = {**java, "createdAt": "2026-08-01T00:00:01Z"}
        seeded = {"id": 2, "createdAt": "2026-07-31T00:00:00Z"}
        send = Mock(side_effect=[response(201, json.dumps(java)), response(201, json.dumps(target)),
                                 response(200, json.dumps([java, seeded])), response(200, json.dumps([target, seeded])),
                                 response(200, json.dumps([java, seeded])), response(200, json.dumps([java, seeded]))])
        report = execute([create, listing, listing], self.bases, self.stores, send, Mock(return_value={}))
        self.assertEqual([row["apiDifferences"] for row in report["results"]], [[], [], ["body"]])

    def test_private_sender_only_signs_the_configured_stage(self):
        base = "https://testabc.execute-api.us-east-1.amazonaws.com/parity"
        credentials = ("example-access", "example-secret", "example-token")
        with patch("replay.send") as send:
            sender = private_stage_sender(base, "us-east-1", credentials)
            sender(base, self.read)
            send.assert_called_with(base, self.read, credentials, "us-east-1")
            sender(self.bases["java"], self.read)
            send.assert_called_with(self.bases["java"], self.read, None, "us-east-1")
        with self.assertRaises(ValueError):
            private_stage_sender("https://example.com/parity", "us-east-1", credentials)

    def test_sigv4_keeps_request_payload_bytes_and_canonicalizes_query_order(self):
        region = "us-east-1"
        base = urlsplit("https://testabc.execute-api.us-east-1.amazonaws.com")
        credentials = ("example-access", "example-secret", "example-token")
        now = datetime(2026, 11, 30, 9, 27, 4, tzinfo=timezone.utc)
        path = "/parity/api/announcements"
        payload = '{"title":"café"}'.encode("latin-1")
        signed = sigv4_headers("POST", base, path + "?x=%20&query=true", payload, credentials, region, now)
        self.assertEqual(signed, sigv4_headers("POST", base, path + "?query=true&x=%20", payload, credentials, region, now))
        self.assertEqual(signed["x-amz-security-token"], "example-token")
        self.assertTrue(signed["authorization"].startswith(
            "AWS4-HMAC-SHA256 Credential=example-access/20261130/us-east-1/execute-api/aws4_request, "))
        self.assertNotEqual(signed["authorization"], sigv4_headers(
            "POST", base, path + "?x=%20&query=true", payload.decode("latin-1").encode("utf-8"),
            credentials, region, now)["authorization"])

    def test_external_snapshot_refuses_write_cases(self):
        with self.assertRaisesRegex(ValueError, "read-only"):
            execute([self.write], self.bases, {}, starting_state={"java": {}, "lambda": {}})

    def test_gateway_transport_headers_are_not_service_headers(self):
        java = {**response(200, "{}"), "headers": {"content-type": ["application/json"]}}
        target = {**response(200, "{}"), "headers": {"content-type": ["application/json"],
                                                     "server": ["Server"], "x-lp-local-function": ["announcements"]}}
        self.assertEqual(compare(java, target), [])
        target["headers"]["content-type"] = ["application/json;charset=UTF-8"]
        self.assertEqual(compare(java, target), ["headers"])

    def test_vary_field_lines_are_equivalent_without_ignoring_missing_tokens(self):
        java = {**response(404, "{}"), "headers": {
            "vary": ["Origin", "Access-Control-Request-Method", "Access-Control-Request-Headers"]}}
        target = {**response(404, "{}"), "headers": {
            "vary": ["origin, Access-Control-Request-Headers, Access-Control-Request-Method"]}}
        self.assertEqual(compare(java, target), [])
        target["headers"]["vary"] = ["Origin, Access-Control-Request-Method"]
        self.assertEqual(compare(java, target), ["headers"])
        del target["headers"]["vary"]
        self.assertEqual(compare(java, target), ["headers"])


if __name__ == "__main__":
    unittest.main()
