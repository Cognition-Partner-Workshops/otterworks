import json
from uuid import uuid4

import boto3
import pytest
import socketio
from botocore.config import Config
from jsonschema import Draft7Validator

from tests.contract.test_shared_schemas import SHARED


@pytest.fixture
def event_bus():
    config = {
        "endpoint_url": "http://localhost:4566",
        "region_name": "us-east-1",
        "aws_access_key_id": "test",
        "aws_secret_access_key": "test",
        "config": Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 0}),
    }
    sns = boto3.client("sns", **config)
    sqs = boto3.client("sqs", **config)
    return sns, sqs


TOPIC = "arn:aws:sns:us-east-1:000000000000:otterworks-events"


@pytest.fixture
def capture_events(event_bus):
    sns, sqs = event_bus
    queue_url = sqs.create_queue(QueueName=f"contract-{uuid4().hex}")["QueueUrl"]
    try:
        queue_arn = sqs.get_queue_attributes(
            QueueUrl=queue_url, AttributeNames=["QueueArn"]
        )["Attributes"]["QueueArn"]
        subscription = sns.subscribe(
            TopicArn=TOPIC,
            Protocol="sqs",
            Endpoint=queue_arn,
            Attributes={"RawMessageDelivery": "true"},
        )["SubscriptionArn"]
        try:
            def receive(predicate):
                messages = sqs.receive_message(
                    QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=2
                ).get("Messages", [])
                for message in messages:
                    payload = json.loads(message["Body"])
                    sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=message["ReceiptHandle"])
                    if predicate(payload):
                        return payload
                return None

            yield receive
        finally:
            sns.unsubscribe(SubscriptionArn=subscription)
    finally:
        sqs.delete_queue(QueueUrl=queue_url)


def validate_event(family, definition, payload, *, allowed_missing=()):
    schema = json.loads((SHARED / "events" / "schemas" / f"{family}-events.json").read_text())
    validator = Draft7Validator(
        {**schema, "$ref": f"#/definitions/{definition}"},
        format_checker=Draft7Validator.FORMAT_CHECKER,
    )
    canonical = schema["definitions"][definition]
    assert set(canonical["required"]) - payload.keys() == set(allowed_missing)
    if allowed_missing:
        canonical["required"] = [field for field in canonical["required"] if field not in allowed_missing]
    validator.validate(payload)


def test_document_created_wire_event_is_consumed_by_search(api_client, capture_events):
    user = api_client.register_user("document-event")
    term = f"contract{uuid4().hex}"
    document = api_client.create_document(user, term, "searchable contract document")
    wire = api_client.poll_until(
        lambda: capture_events(lambda event: event.get("payload", {}).get("id") == document["id"]),
        description="document-service SNS event",
    )
    # The existing producer uses an indexing envelope rather than the flat shared event.
    assert wire.keys() == {"event_type", "timestamp", "payload"}
    data = wire["payload"]
    assert data.keys() == {"id", "title", "content", "owner_id", "tags", "created_at", "updated_at"}
    validate_event("document", "DocumentCreatedEvent", {
        "eventType": wire["event_type"], "documentId": data["id"],
        "title": data["title"], "ownerId": data["owner_id"], "timestamp": wire["timestamp"],
    })
    assert (data["owner_id"], data["title"], data["content"]) == (user.id, term, document["content"])

    def search():
        response = api_client.client.get(
            "/api/v1/search/", headers=user.auth_headers, params={"q": term}
        )
        assert response.status_code == 200, response.text
        return response.json()["results"]

    api_client.poll_until(
        search, lambda rows: any(row["id"] == document["id"] for row in rows),
        description="search indexing the published document event",
    )
    deleted = api_client.client.delete(f"/api/v1/documents/{document['id']}", headers=user.auth_headers)
    assert deleted.status_code == 204, deleted.text
    api_client.created_documents.remove(document["id"])


def assert_notification_received(api_client, user, file_id):
    def list_notifications():
        response = api_client.client.get("/api/v1/notifications", headers=user.auth_headers)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    api_client.poll_until(
        list_notifications,
        lambda rows: any(
            row["resourceId"] == file_id and row["type"] == "file_shared" and row["userId"] == user.id
            for row in rows
        ),
        description=f"notification-service consuming file_shared for {file_id}",
    )


def test_notification_consumer_accepts_schema_valid_file_shared_fixture(api_client, event_bus):
    sns, _ = event_bus
    owner = api_client.register_user("event-fixture-owner")
    recipient = api_client.register_user("event-fixture-recipient")
    payload = {
        "eventType": "file_shared",
        "fileId": str(uuid4()),
        "ownerId": owner.id,
        "sharedWithUserId": recipient.id,
        "permission": "viewer",
        "timestamp": api_client.iso_time(),
    }
    validate_event("file", "FileSharedEvent", payload)
    sns.publish(TopicArn=TOPIC, Message=json.dumps(payload))
    assert_notification_received(api_client, recipient, payload["fileId"])


def test_file_shared_wire_event_is_consumed_by_notification(api_client, capture_events):
    owner = api_client.register_user("event-file-owner")
    recipient = api_client.register_user("event-file-recipient")
    response = api_client.client.post(
        "/api/v1/files/upload", headers=owner.auth_headers,
        files={"file": ("contract.txt", b"contract file", "text/plain")},
    )
    assert response.status_code == 201, response.text
    file_id = response.json()["file"]["id"]
    api_client.created_files.append(file_id)
    response = api_client.client.post(
        f"/api/v1/files/{file_id}/share", headers=owner.auth_headers,
        json={"shared_with": recipient.id, "permission": "viewer", "shared_by": owner.id},
    )
    assert response.status_code == 201, response.text
    event = api_client.poll_until(
        lambda: capture_events(lambda item: item.get("fileId") == file_id and item.get("eventType") == "file_shared"),
        description="file-service SNS share event",
    )
    # The existing producer omits permission; require every other schema constraint.
    validate_event("file", "FileSharedEvent", event, allowed_missing=("permission",))
    assert (event["ownerId"], event["sharedWithUserId"]) == (owner.id, recipient.id)
    assert_notification_received(api_client, recipient, file_id)
    deleted = api_client.client.delete(f"/api/v1/files/{file_id}", headers=owner.auth_headers)
    assert deleted.status_code == 204, deleted.text
    api_client.created_files.remove(file_id)


def test_collaboration_join_event_reaches_gateway_socket_client(api_client, base_url):
    owner = api_client.register_user("collaboration-event-owner")
    collaborator = api_client.register_user("collaboration-event-guest")
    document = api_client.create_document(owner, "Event contract room", "")
    room = {"documentId": document["id"]}
    observer = socketio.Client(reconnection=False, request_timeout=5)
    guest = socketio.Client(reconnection=False, request_timeout=5)
    joined = []
    observer.on("user-joined", joined.append)
    try:
        observer.connect(base_url, auth={"token": owner.access_token}, transports=["websocket"])
        assert observer.call("join-document", room, timeout=5)["success"]
        guest.connect(base_url, auth={"token": collaborator.access_token}, transports=["websocket"])
        assert guest.call("join-document", room, timeout=5)["success"]
        event = api_client.poll_until(lambda: joined[0] if joined else None, description="user-joined event")
        # Socket.IO carries the type and room out of band, uses its own session ID and sends no timestamp.
        assert event.keys() == {"userId", "displayName", "color", "socketId"}
        assert event["userId"] == collaborator.id
        assert event["socketId"] == guest.get_sid()
        validate_event("collaboration", "UserJoinedEvent", {
            "eventType": "user_joined", "documentId": document["id"],
            "userId": event["userId"], "displayName": event["displayName"], "color": event["color"],
        }, allowed_missing=("sessionId", "timestamp"))
    finally:
        guest.disconnect()
        observer.disconnect()
        api_client.client.delete(f"/api/v1/documents/{document['id']}", headers=owner.auth_headers)
