import base64
import json
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from feedback import AVERAGE, DETAIL_TYPE, INSERT, ROOT, SOURCE, DataStore, Intake, consume, handle
from verify_private import aurora_writer

VALID = {"userId": "u-1", "rating": 5, "message": "Delivered"}


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.events = Mock()
        self.events.put_events.return_value = {"FailedEntryCount": 0, "Entries": [{"EventId": "evt"}]}
        self.store = Mock()
        self.intake = Intake(self.events, "my-run-bus")

    def post(self, body=VALID, **extra):
        event = {"httpMethod": "POST", "path": ROOT, "headers": {"Content-Type": "application/json"},
                 "body": json.dumps(body)}
        return handle({**event, **extra}, self.intake, self.store)

    def test_posts_to_own_bus_without_accessing_database(self):
        result = self.post(body=None, **{
            "requestContext": {"stage": "feedback"},
            "isBase64Encoded": True,
        })
        self.assertEqual(result["statusCode"], 400)
        payload = base64.b64encode(json.dumps(VALID).encode()).decode()
        result = handle({"httpMethod": "POST", "path": ROOT, "body": payload,
                         "headers": {"content-type": "application/json"}, "isBase64Encoded": True},
                        self.intake, self.store)
        self.assertEqual(result["statusCode"], 202)
        entry = self.events.put_events.call_args.kwargs["Entries"][0]
        detail = json.loads(entry["Detail"])
        submission_id = json.loads(result["body"])["submissionId"]
        self.assertEqual(str(UUID(submission_id)), submission_id)
        self.assertEqual(detail["submissionId"], submission_id)
        self.assertEqual({key: detail[key] for key in VALID}, VALID)
        self.assertEqual((entry["EventBusName"], entry["Source"], entry["DetailType"]),
                         ("my-run-bus", SOURCE, DETAIL_TYPE))
        self.assertEqual(self.store.mock_calls, [])

    def test_does_not_acknowledge_unconfirmed_events(self):
        for response in ({"FailedEntryCount": 1, "Entries": [{"ErrorCode": "InternalFailure"}]},
                         {"FailedEntryCount": 0, "Entries": [{}]}):
            with self.subTest(response=response), self.assertLogs("feedback", level="ERROR"):
                self.events.put_events.return_value = response
                self.assertEqual(self.post()["statusCode"], 503)
        self.events.put_events.side_effect = TimeoutError()
        with self.assertLogs("feedback", level="ERROR"):
            self.assertEqual(self.post()["statusCode"], 503)

    def test_rejects_bad_payload_before_event(self):
        for invalid in (None, [], {}, {**VALID, "rating": "5"}, {**VALID, "rating": True},
                        {**VALID, "rating": 6}, {**VALID, "message": "  "},
                        {**VALID, "message": "\0"}, {**VALID, "userId": "😀" * 51}):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.post(invalid)["statusCode"], 400)
        self.assertEqual(self.post(headers={"Content-Type": "text/plain"})["statusCode"], 415)
        empty_post = {"httpMethod": "POST", "path": ROOT, "body": "",
                      "headers": {"Content-Type": "text/plain", "Accept": "application/json"}}
        self.assertEqual(handle(empty_post, self.intake, self.store)["statusCode"], 415)
        self.events.put_events.assert_not_called()

    def test_negotiates_receipt_before_publishing(self):
        for accept in ("application/xml", "application/json;q=0, */*;q=1",
                       "application/json;profile", 'application/json"', "application/json;q=1e0",
                       "application/json;profile=, */*"):
            with self.subTest(accept=accept):
                response = self.post(headers={"Content-Type": "application/json", "aCcEpT": accept})
                self.assertEqual((response["statusCode"], response["body"]), (406, ""))
                self.assertEqual(response["headers"]["Content-Type"], "application/json")
        self.events.put_events.assert_not_called()
        for accept in ("application/*", "text/html, application/xml;q=0.9, */*;q=0.8",
                       "application/json;"):
            with self.subTest(accept=accept):
                self.assertEqual(self.post(headers={"Content-Type": "application/json", "Accept": accept})
                                 ["statusCode"], 202)

    def test_rejects_unoffered_receipt_profile_but_accepts_wildcard_fallback(self):
        profile = 'application/json;profile="https://example.org/feedback-v2"'
        headers = {"Content-Type": "application/json", "Accept": profile}
        response = self.post(headers=headers)
        self.assertEqual((response["statusCode"], response["headers"], response["body"]),
                         (406, {"Content-Type": "application/json"}, ""))
        self.events.put_events.assert_not_called()
        response = self.post(headers={**headers, "Accept": profile + ";q=0, */*;q=1"})
        self.assertEqual((response["statusCode"], response["headers"]["Content-Type"]), (202, "application/json"))
        self.events.put_events.assert_called_once()

    def test_negotiates_the_json_representation_for_both_reads(self):
        for path in (ROOT, ROOT + "/average-rating"):
            request = {"httpMethod": "GET", "path": path, "queryStringParameters": {"userId": "test"}}
            for accept in ("application/xml", "application/json;q=0", "application/json;q=0, */*;q=1",
                           "application/vnd.test+json", "*/*;q=0", "garbage, */*",
                           'application/json;note="a,b;c";q=0',
                           'application/json;profile="https://example.org/feedback-v2"',
                           "application/json;profile", 'application/json"', "application/json;q=1e0",
                           "application/json;profile=, */*", "application/json;;q=0;"):
                with self.subTest(path=path, accept=accept):
                    response = handle({**request, "multiValueHeaders": {"aCcEpT": accept.split(", ")}},
                                      self.intake, self.store)
                    self.assertEqual((response["statusCode"], response["headers"], response["body"]),
                                     (406, {"Content-Type": "application/json", "Vary": "Accept"}, ""))
        self.assertEqual(self.store.mock_calls, [])
        self.store.by_user.return_value = []
        self.store.average.return_value = 0
        for path in (ROOT, ROOT + "/average-rating"):
            for accept in ("text/html, application/*;q=0.5", "*", "application/json; q = 0.5",
                           "application/json;", "application/json; ;q=0.5;",
                           'application/json;profile="https://example.org/feedback-v2";q=0, */*;q=1',
                           'application/json;profile="https://example.org/feedback-v2";q=0, application/json;q=0.5'):
                request = {"httpMethod": "GET", "path": path, "queryStringParameters": {"userId": "test"},
                           "headers": {"Accept": accept}}
                result = handle(request, self.intake, self.store)
                self.assertEqual((result["statusCode"], result["headers"]["Content-Type"]),
                                 (200, "application/json"))
                self.assertEqual(result["headers"]["Vary"], "Accept")
        request = {"httpMethod": "GET", "path": ROOT}
        self.assertEqual(handle({**request, "headers": {"Accept": "application/xml"}},
                                self.intake, self.store)["statusCode"], 406)
        response = handle({**request, "headers": {"Accept": "application/json"}}, self.intake, self.store)
        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(response["headers"]["Vary"], "Accept")

    def test_reads_rest_proxy_query_and_v2_average(self):
        self.store.by_user.return_value = []
        self.store.average.return_value = 3.5
        get = {"httpMethod": "GET", "path": ROOT}
        self.assertEqual(handle(get, self.intake, self.store)["statusCode"], 400)
        result = handle({**get, "multiValueQueryStringParameters": {"userId": ["a+b", "x y"]}},
                        self.intake, self.store)
        self.assertEqual(json.loads(result["body"]), [])
        self.store.by_user.assert_called_once_with("a+b,x y")
        result = handle({"rawPath": AVERAGE, "requestContext": {"http": {"method": "GET"}}},
                        self.intake, self.store)
        self.assertEqual(json.loads(result["body"]), {"averageRating": 3.5})
        self.assertEqual(handle({**get, "path": ROOT + "/anything"}, self.intake, self.store)["statusCode"], 404)

    def records(self):
        self.post()
        detail = json.loads(self.events.put_events.call_args.kwargs["Entries"][0]["Detail"])
        body = json.dumps({"source": SOURCE, "detail-type": DETAIL_TYPE, "detail": detail})
        return [{"messageId": msg_id, "body": body} for msg_id in ("m1", "m2")]

    def test_head_uses_get_status_and_headers_without_the_body(self):
        self.store.by_user.return_value = []
        self.store.average.return_value = 3.5
        for path, status, params in ((ROOT, 200, {"userId": "alice"}), (ROOT, 400, {}), (AVERAGE, 200, {})):
            with self.subTest(path=path, status=status):
                event = {"path": path, "queryStringParameters": params}
                get = handle({**event, "httpMethod": "GET"}, self.intake, self.store)
                head = handle({**event, "httpMethod": "HEAD"}, self.intake, self.store)
                self.assertEqual(head["statusCode"], status)
                self.assertEqual(head["headers"], get["headers"])
                self.assertEqual(head["body"], "")

    def test_options_advertises_methods_without_reading_or_publishing(self):
        for path, allow in ((ROOT, "GET,HEAD,POST,OPTIONS"), (AVERAGE, "GET,HEAD,OPTIONS")):
            with self.subTest(path=path):
                response = handle({"httpMethod": "OPTIONS", "path": path}, self.intake, self.store)
                self.assertEqual(response, {"statusCode": 200, "headers": {"Allow": allow}, "body": ""})
        self.store.by_user.assert_not_called()
        self.store.average.assert_not_called()
        self.events.put_events.assert_not_called()

    def test_duplicate_delivery_reuses_submission_key_and_does_not_fail(self):
        rds = Mock()
        rds.execute_statement.side_effect = [{"numberOfRecordsUpdated": 1}, {"numberOfRecordsUpdated": 0}]
        with patch.dict("os.environ", CLUSTER_ARN="cluster", SECRET_ARN="secret", DB_NAME="db"):
            result = consume({"Records": self.records()}, DataStore(rds))
        self.assertEqual(result, {"batchItemFailures": []})
        first, second = [call.kwargs for call in rds.execute_statement.call_args_list]
        self.assertEqual(first, second)
        self.assertEqual(first["sql"], INSERT)
        self.assertIn("ON CONFLICT (submission_id) DO NOTHING", first["sql"])

    def test_reports_only_retryable_batch_items(self):
        records = self.records()
        self.store.persist.side_effect = [TimeoutError(), True]
        with self.assertLogs("feedback", level="ERROR"):
            result = consume({"Records": records}, self.store)
        self.assertEqual(result, {"batchItemFailures": [{"itemIdentifier": "m1"}]})

    def test_private_verifier_uses_writer_from_selected_cluster(self):
        rds = Mock()
        rds.describe_db_clusters.return_value = {"DBClusters": [{"DBClusterMembers": [
            {"DBInstanceIdentifier": "new-run-reader", "IsClusterWriter": False},
            {"DBInstanceIdentifier": "new-run-primary", "IsClusterWriter": True},
        ]}]}
        writer = {"DBInstanceIdentifier": "new-run-primary"}
        rds.describe_db_instances.return_value = {"DBInstances": [writer]}
        self.assertEqual(aurora_writer(rds, "arn:aws:rds:us-east-1:123456789012:cluster:new-run"), writer)
        rds.describe_db_clusters.assert_called_once_with(DBClusterIdentifier="new-run")
        rds.describe_db_instances.assert_called_once_with(DBInstanceIdentifier="new-run-primary")
