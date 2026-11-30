from datetime import datetime, timezone
from itertools import cycle
import json
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import urlsplit

from replay import ANNOUNCEMENTS, compare, execute, private_stage_sender, sigv4_headers, snapshot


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
        with self.assertRaisesRegex(ValueError, "read-only"):
            execute([], self.bases, {}, starting_state={"java": {}, "lambda": {}}, supplemental=True)

    def test_reference_rejects_matching_errors(self):
        send = Mock(return_value=response(500, "{}"))
        report = execute([self.common], self.bases, self.stores, send, Mock(return_value={}),
                         reference_statuses={"health": 200})
        self.assertEqual(report["results"][0]["apiDifferences"], ["expected status"])

    def test_expected_rejection_must_not_write_even_if_both_return_success(self):
        before = {ANNOUNCEMENTS: {"count": 0, "sha256": "empty"}}
        after = {ANNOUNCEMENTS: {"count": 1, "sha256": "changed"}}
        report = execute([self.write], self.bases, self.stores, Mock(return_value=response(200, "{}")),
                         Mock(side_effect=[before, before, after, after]), reference_statuses={"publish": 404})
        self.assertFalse(report["results"][0]["storedData"]["unchanged"])
        self.assertEqual(report["counts"]["announcements"]["storedData"]["failed"], 1)

    def test_supplemental_uses_verified_draft_id_and_keeps_separate_counts(self):
        unknown = {**response(404, "{}"), "headers": {
            "vary": ["Origin, Access-Control-Request-Method", "Access-Control-Request-Headers"]}}
        created_java = {"id": 17, "createdAt": "2026-11-30T08:48:53.999999840Z", "published": False}
        stored_java = {**created_java, "createdAt": "2026-11-30T08:48:54Z"}
        stored_lambda = {**created_java, "createdAt": "2026-11-30T08:48:56.123Z"}
        published_java = {**stored_java, "published": True}
        published_lambda = {**stored_lambda, "published": True}
        rows = {dsn: {} for dsn in self.stores.values()}
        created = {"java": created_java, "lambda": stored_lambda}
        persisted = {"java": stored_java, "lambda": stored_lambda}
        published = {"java": published_java, "lambda": published_lambda}

        def send_case(base, case):
            side = next(name for name, url in self.bases.items() if url == base)
            table = rows[self.stores[side]]
            case_id = case.get("id")
            if case_id in ("draft-create", "draft-publish"):
                row = persisted[side] if case_id == "draft-create" else published[side]
                table[row["id"]] = {**row, "created_at": row["createdAt"].removesuffix("Z")}
                del table[row["id"]]["createdAt"]
                return response(201 if case_id == "draft-create" else 200,
                                json.dumps(created[side] if case_id == "draft-create" else published[side]))
            if case_id == "draft-read":
                row = dict(table[17])
                row["createdAt"] = row.pop("created_at") + "Z"
                return response(200, json.dumps(row))
            if case_id in ("unknown-get", "unknown-post"):
                return unknown
            return response(200 if case_id == "health" else 503, "{}")

        def connect(dsn):
            table = rows[dsn]
            conn = MagicMock()
            cursor = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (len(table),)
            cursor.execute.side_effect = cycle((None, [(dict(row),) for row in table.values()]))
            return conn

        send = Mock(side_effect=send_case)
        with patch.dict(sys.modules, {"psycopg": Mock(connect=connect, sql=MagicMock())}):
            report = execute([self.common], self.bases, self.stores, send, supplemental=True)
        self.assertEqual(len(report["results"]), 1)
        self.assertEqual(report["supplemental"]["counts"], {
            "api": {"selected": 5, "passed": 5, "failed": 0, "unrun": 0},
            "storedData": {"selected": 3, "passed": 3, "failed": 0, "unrun": 0},
        })
        self.assertEqual([row["path"] for row in report["supplemental"]["results"]][-2:],
                         ["/api/announcements/17/publish", "/api/announcements/17"])
        self.assertEqual(report["supplemental"]["results"][2]["javaResponse"]["body"], json.dumps(created_java))
        create, publish = [row["storedData"]["java"][ANNOUNCEMENTS]
                           for row in report["supplemental"]["results"][2:4]]
        self.assertEqual((create["count"], publish["count"]), (1, 1))
        self.assertNotEqual(create["sha256"], publish["sha256"])
        self.assertEqual(report["diagnostics"]["lambdaIdentity"]["status"], 503)
        self.assertEqual(send.call_args.args[0], self.bases["lambda"])

    def test_supplemental_fails_missing_vary_write_side_effect_and_unverified_id(self):
        equal = {ANNOUNCEMENTS: {"count": 0, "sha256": "empty"}}
        mutated = {ANNOUNCEMENTS: {"count": 1, "sha256": "changed"}}
        missing_vary = {**response(404, "{}"), "headers": {}}
        for left_id, right_id in ((None, None), (1, 2)):
            with self.subTest(left_id=left_id, right_id=right_id):
                draft = {"id": left_id, "createdAt": "2026-11-30T08:48:53Z", "published": False}
                send = Mock(side_effect=[response(500, "{}")] * 2 + [missing_vary] * 2 + [
                    response(201, json.dumps(draft)), response(201, json.dumps({**draft, "id": right_id})),
                    response(200, "{}"),
                ])
                state = Mock(side_effect=[equal, equal, mutated, mutated, mutated, mutated])
                report = execute([], self.bases, self.stores, send, state, supplemental=True)
                supplemental = report["supplemental"]
                self.assertEqual(supplemental["counts"]["api"], {"selected": 5, "passed": 0, "failed": 3, "unrun": 2})
                self.assertIn("expected status", supplemental["results"][0]["apiDifferences"])
                self.assertIn("required Vary", supplemental["results"][1]["apiDifferences"])
                self.assertIn("created announcement", supplemental["results"][2]["apiDifferences"])
                self.assertFalse(supplemental["results"][1]["storedData"]["unchanged"])
                self.assertTrue(all("unrun" in result for result in supplemental["results"][-2:]))

    def test_supplemental_is_unrun_if_starting_stores_differ(self):
        send = Mock()
        report = execute([], self.bases, self.stores, send, Mock(side_effect=[{}, {"other": True}]),
                         supplemental=True)
        self.assertEqual(report["supplemental"]["counts"]["api"]["unrun"], 5)
        self.assertEqual(report["supplemental"]["counts"]["storedData"]["unrun"], 3)
        send.assert_not_called()

    def test_snapshot_only_normalizes_verified_persisted_timestamps(self):
        psycopg = MagicMock()
        cursor = psycopg.connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)
        with patch.dict(sys.modules, {"psycopg": psycopg}):
            cursor.execute.side_effect = [None, iter([({"id": 7, "created_at": "2026-11-30T08:48:53.534876"},)])]
            matched = snapshot("dsn", (ANNOUNCEMENTS,), {7: "2026-11-30T08:48:53.534876Z"})[ANNOUNCEMENTS]
            cursor.execute.side_effect = [None, iter([({"id": 7, "created_at": "2026-11-30T08:48:53.534877"},)])]
            mismatched = snapshot("dsn", (ANNOUNCEMENTS,), {
                7: "2026-11-30T08:48:53.534876Z", 8: "2026-11-30T08:48:53Z",
            })[ANNOUNCEMENTS]
        self.assertNotIn("timestampMismatches", matched)
        self.assertNotEqual(matched["sha256"], mismatched["sha256"])
        self.assertEqual(mismatched["timestampMismatches"], {7: "2026-11-30T08:48:53.534877", 8: None})

    def test_snapshot_accepts_postgres_fraction_widths_and_separators(self):
        psycopg = MagicMock()
        cursor = psycopg.connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)
        with patch.dict(sys.modules, {"psycopg": psycopg}):
            for fraction in ("", "1", "12", "123", "1234", "08825", "123456"):
                for separator in ("T", " "):
                    with self.subTest(fraction=fraction, separator=separator):
                        timestamp = f"2026-11-30{separator}09:13:51"
                        if fraction:
                            timestamp += "." + fraction
                        cursor.execute.side_effect = [None, [({"id": 7, "created_at": timestamp},)]]
                        expected = "2026-11-30T09:13:51." + fraction.ljust(6, "0") + "Z"
                        result = snapshot("dsn", (ANNOUNCEMENTS,), {7: expected})[ANNOUNCEMENTS]
                        self.assertNotIn("timestampMismatches", result)

    def test_snapshot_reports_invalid_postgres_timestamp(self):
        psycopg = MagicMock()
        cursor = psycopg.connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)
        with patch.dict(sys.modules, {"psycopg": psycopg}):
            timestamp = "2026-11-30T09:13:51.0882501"
            cursor.execute.side_effect = [None, [({"id": 7, "created_at": timestamp},)]]
            result = snapshot("dsn", (ANNOUNCEMENTS,),
                              {7: "2026-11-30T09:13:51.088250Z"})[ANNOUNCEMENTS]
        self.assertEqual(result["timestampMismatches"], {7: timestamp})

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

    def test_allow_order_is_immaterial_but_methods_must_match(self):
        java = {**response(405, "{}"), "headers": {"allow": ["GET, POST"]}}
        target = {**response(405, "{}"), "headers": {"allow": ["POST,GET"]}}
        self.assertEqual(compare(java, target), [])
        for allowed in ("POST,GET,HEAD", "POST,get"):
            target["headers"]["allow"] = [allowed]
            self.assertEqual(compare(java, target), ["headers"])


if __name__ == "__main__":
    unittest.main()
