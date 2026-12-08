import json
import logging
from datetime import datetime
from unittest.mock import Mock

import pytest

from processor import FINAL_FAILURE, MATCH_OBJECT, process_batch

BUCKET = "upload-bucket"
TABLE = "file-metadata"
FILE_ID = "synthetic-id"
KEY = f"files/synthetic owner/{FILE_ID}"


class HeadError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


def message(message_id="m1", key="files/synthetic+owner/synthetic-id", count=1):
    return {
        "messageId": message_id,
        "attributes": {"ApproximateReceiveCount": str(count)},
        "body": json.dumps({
            "Records": [{
                "eventName": "ObjectCreated:Put",
                "s3": {"bucket": {"name": BUCKET}, "object": {"key": key}},
            }]
        }),
    }


@pytest.fixture
def clients():
    s3, dynamodb = Mock(), Mock()
    s3.head_object.return_value = {"ContentLength": 12}
    dynamodb.get_item.return_value = {"Item": {
        "status": {"S": "processing"},
        "size_bytes": {"N": "12"},
        "s3_key": {"S": KEY},
    }}
    return s3, dynamodb


def run(clients, *records):
    return process_batch({"Records": records}, *clients, TABLE, BUCKET, 5)


def test_marks_matching_object_ready(clients, caplog):
    s3, dynamodb = clients
    caplog.set_level(logging.INFO)

    assert run(clients, message()) == {"batchItemFailures": []}

    s3.head_object.assert_called_once_with(Bucket=BUCKET, Key=KEY)
    dynamodb.get_item.assert_called_once_with(
        TableName=TABLE, Key={"id": {"S": FILE_ID}}, ConsistentRead=True
    )
    update = dynamodb.update_item.call_args.kwargs
    assert update["Key"] == {"id": {"S": FILE_ID}}
    assert update["ConditionExpression"] == MATCH_OBJECT
    values = update["ExpressionAttributeValues"]
    assert values[":key"] == {"S": KEY}
    assert values[":ready"] == {"S": "ready"}
    assert values[":processor"] == {"S": "lambda"}
    assert datetime.fromisoformat(values[":now"]["S"]).utcoffset().total_seconds() == 0
    assert json.loads(caplog.messages[-1]) == {
        "message_id": "m1", "file_id": FILE_ID, "receive_count": 1, "outcome": "ready"
    }


def test_missing_status_is_processed_for_golden_upload(clients):
    _, dynamodb = clients
    del dynamodb.get_item.return_value["Item"]["status"]

    assert run(clients, message()) == {"batchItemFailures": []}
    dynamodb.update_item.assert_called_once()


@pytest.mark.parametrize(("size", "reason"), [(0, "empty_object"), (13, "size_mismatch")])
def test_invalid_size_marks_failed_and_acknowledges(clients, size, reason):
    s3, dynamodb = clients
    s3.head_object.return_value = {"ContentLength": size}

    assert run(clients, message()) == {"batchItemFailures": []}
    update = dynamodb.update_item.call_args.kwargs
    assert update["ConditionExpression"].startswith(MATCH_OBJECT)
    assert update["ExpressionAttributeValues"][":reason"] == {"S": reason}
    assert update["ExpressionAttributeValues"][":failed"] == {"S": "failed"}


def test_explicitly_ready_duplicate_does_not_write(clients):
    _, dynamodb = clients
    dynamodb.get_item.return_value["Item"]["status"] = {"S": "ready"}

    assert run(clients, message()) == {"batchItemFailures": []}
    dynamodb.update_item.assert_not_called()


@pytest.mark.parametrize("count", [1, 5])
def test_missing_item_is_not_created(clients, count):
    _, dynamodb = clients
    dynamodb.get_item.return_value = {}
    test_event = {"messageId": "test", "body": '{"Event":"s3:TestEvent"}'}

    assert run(clients, message(count=count), test_event) == {
        "batchItemFailures": [{"itemIdentifier": "m1"}]
    }
    dynamodb.update_item.assert_not_called()


def test_mismatched_key_cannot_update_another_item(clients):
    _, dynamodb = clients
    dynamodb.get_item.return_value["Item"]["s3_key"] = {"S": "files/someone-else/id"}

    assert run(clients, message(count=5)) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    dynamodb.update_item.assert_not_called()


@pytest.mark.parametrize("code", ["404", "503"])
def test_head_error_retries_without_marking_failed(clients, caplog, code):
    s3, dynamodb = clients
    s3.head_object.side_effect = HeadError(code)
    caplog.set_level(logging.INFO)

    assert run(clients, message(count=4)) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    dynamodb.get_item.assert_not_called()
    dynamodb.update_item.assert_not_called()
    assert json.loads(caplog.messages[-1]) == {
        "message_id": "m1", "file_id": FILE_ID,
        "receive_count": 4, "outcome": "retry", "error": code
    }


@pytest.mark.parametrize("count", [5, 6])
def test_final_head_error_marks_existing_item_failed_but_returns_failure(clients, caplog, count):
    s3, dynamodb = clients
    s3.head_object.side_effect = HeadError("404")
    caplog.set_level(logging.INFO)

    assert run(clients, message(count=count)) == {
        "batchItemFailures": [{"itemIdentifier": "m1"}]
    }
    update = dynamodb.update_item.call_args.kwargs
    assert update["ConditionExpression"] == (
        MATCH_OBJECT + " AND (attribute_not_exists(#status) OR #status <> :ready)"
    )
    assert update["ExpressionAttributeValues"][":reason"] == {"S": FINAL_FAILURE}
    assert update["ExpressionAttributeValues"][":processor"] == {"S": "lambda"}
    assert json.loads(caplog.messages[-1])["outcome"] == "failed_after_retries"


@pytest.mark.parametrize("status", [None, "ready"])
def test_final_head_error_does_not_overwrite_ready(clients, status):
    s3, dynamodb = clients
    s3.head_object.side_effect = HeadError("404")
    item = dynamodb.get_item.return_value["Item"]
    if status is None:
        del item["status"]
    else:
        item["status"] = {"S": status}

    assert run(clients, message(count=5)) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    dynamodb.update_item.assert_not_called()
