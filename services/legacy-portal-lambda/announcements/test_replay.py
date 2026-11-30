import unittest
from unittest.mock import Mock

from replay import ANNOUNCEMENTS, compare, execute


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


if __name__ == "__main__":
    unittest.main()
