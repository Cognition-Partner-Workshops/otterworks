import json
import logging
import os
from datetime import UTC, datetime
from functools import cache
from urllib.parse import unquote_plus

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MATCH_OBJECT = "attribute_exists(id) AND s3_key = :key"
FINAL_FAILURE = "processing failed after retries"


def mark_failed(dynamodb, table, file_id, key, reason, *, protect_ready=False):
    values = {
        ":key": {"S": key},
        ":failed": {"S": "failed"},
        ":reason": {"S": reason},
        ":processor": {"S": "lambda"},
    }
    condition = MATCH_OBJECT
    if protect_ready:
        condition += " AND (attribute_not_exists(#status) OR #status <> :ready)"
        values[":ready"] = {"S": "ready"}
    dynamodb.update_item(
        TableName=table,
        Key={"id": {"S": file_id}},
        ConditionExpression=condition,
        UpdateExpression="SET #status = :failed, status_reason = :reason, "
        "processed_by = :processor REMOVE ready_at",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues=values,
    )


def get_metadata(dynamodb, table, file_id):
    return dynamodb.get_item(
        TableName=table, Key={"id": {"S": file_id}}, ConsistentRead=True
    ).get("Item")


def process_object(s3, dynamodb, table, bucket, key, file_id):
    size = s3.head_object(Bucket=bucket, Key=key)["ContentLength"]
    item = get_metadata(dynamodb, table, file_id)
    if item is None:
        raise ValueError("metadata_missing")
    if item["s3_key"]["S"] != key:
        raise ValueError("metadata_key_mismatch")
    if item.get("status") == {"S": "ready"}:
        return "already_ready"

    if size == 0 or size != int(item["size_bytes"]["N"]):
        reason = "empty_object" if size == 0 else "size_mismatch"
        mark_failed(dynamodb, table, file_id, key, reason, protect_ready=True)
        return reason

    dynamodb.update_item(
        TableName=table,
        Key={"id": {"S": file_id}},
        ConditionExpression=MATCH_OBJECT,
        UpdateExpression="SET #status = :ready, ready_at = :now, "
        "processed_by = :processor REMOVE status_reason",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":key": {"S": key},
            ":ready": {"S": "ready"},
            ":now": {"S": datetime.now(UTC).isoformat()},
            ":processor": {"S": "lambda"},
        },
    )
    return "ready"


def finish_failed_attempt(dynamodb, table, file_id, key):
    item = get_metadata(dynamodb, table, file_id)
    if item is None:
        return "retries_exhausted_metadata_missing"
    if item["s3_key"]["S"] != key:
        return "retries_exhausted_metadata_key_mismatch"
    if item.get("status", {"S": "ready"}) == {"S": "ready"}:
        return "retries_exhausted_already_ready"
    mark_failed(dynamodb, table, file_id, key, FINAL_FAILURE, protect_ready=True)
    return "failed_after_retries"


def log_attempt(message_id, file_id, receive_count, outcome, error=None):
    fields = {
        "message_id": message_id,
        "file_id": file_id,
        "receive_count": receive_count,
        "outcome": outcome,
    }
    if error is not None:
        fields["error"] = getattr(error, "response", {}).get("Error", {}).get(
            "Code", type(error).__name__
        )
        if isinstance(error, ValueError):
            fields["error"] = str(error)
    logger.info(json.dumps(fields))


def process_message(message, s3, dynamodb, table, bucket, max_receive_count):
    message_id = message["messageId"]
    receive_count = int(message.get("attributes", {}).get("ApproximateReceiveCount", 1))
    try:
        body = json.loads(message["body"])
        if body.get("Event") == "s3:TestEvent":
            log_attempt(message_id, None, receive_count, "s3_test_event")
            return True
        records = body["Records"]
        if not isinstance(records, list) or not records:
            raise ValueError("invalid_s3_notification")
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        log_attempt(message_id, None, receive_count, "invalid_s3_event", error)
        return False

    success = True
    for record in records:
        file_id = None
        valid_object = False
        try:
            key = unquote_plus(record["s3"]["object"]["key"])
            file_id = key.rsplit("/", 1)[-1]
            if (
                record["s3"]["bucket"]["name"] != bucket
                or not record["eventName"].startswith("ObjectCreated:")
                or not key.startswith("files/")
                or not file_id
            ):
                raise ValueError("unexpected_s3_object")
            valid_object = True
            outcome = process_object(s3, dynamodb, table, bucket, key, file_id)
        except Exception as error:
            success = False
            outcome = "retry"
            if receive_count >= max_receive_count:
                outcome = "retries_exhausted"
                if valid_object:
                    try:
                        outcome = finish_failed_attempt(dynamodb, table, file_id, key)
                    except Exception as final_error:
                        outcome = "final_status_update_failed"
                        error = final_error
            log_attempt(message_id, file_id, receive_count, outcome, error)
        else:
            log_attempt(message_id, file_id, receive_count, outcome)
    return success


def process_batch(event, s3, dynamodb, table, bucket, max_receive_count):
    return {
        "batchItemFailures": [
            {"itemIdentifier": message["messageId"]}
            for message in event["Records"]
            if not process_message(message, s3, dynamodb, table, bucket, max_receive_count)
        ]
    }


@cache
def aws_clients():
    import boto3
    from botocore.config import Config

    config = Config(connect_timeout=1, read_timeout=1, retries={"total_max_attempts": 1})
    return boto3.client("s3", config=config), boto3.client("dynamodb", config=config)


def lambda_handler(event, context):
    s3, dynamodb = aws_clients()
    return process_batch(
        event,
        s3,
        dynamodb,
        os.environ["FILE_METADATA_TABLE"],
        os.environ["UPLOAD_BUCKET"],
        int(os.environ["MAX_RECEIVE_COUNT"]),
    )
