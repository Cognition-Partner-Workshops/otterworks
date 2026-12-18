import os

import pytest
import socketio


pytestmark = [pytest.mark.api_flow, pytest.mark.websocket]


def _collab_url(base_url: str) -> str:
    return os.getenv("OTTERWORKS_COLLAB_WS_URL", base_url.replace("http://", "ws://").replace("https://", "wss://"))


def test_socketio_rejects_missing_or_invalid_token(base_url):
    sio = socketio.Client(reconnection=False, request_timeout=3)
    with pytest.raises(socketio.exceptions.ConnectionError):
        sio.connect(_collab_url(base_url), transports=["websocket"])

    invalid = socketio.Client(reconnection=False, request_timeout=3)
    with pytest.raises(socketio.exceptions.ConnectionError):
        invalid.connect(
            _collab_url(base_url),
            auth={"token": "not-a-valid-token"},
            transports=["websocket"],
        )


def test_socketio_two_owner_sessions_join_same_document_and_presence_updates(api_client, base_url):
    owner = api_client.register_user("ws-owner")
    second_token = api_client.login_user(owner)["accessToken"]
    document = api_client.create_document(
        owner,
        title=f"WebSocket Document {api_client.run_id}",
        content="collaboration body",
    )
    document_id = document["id"]
    received_by_b: list[dict] = []

    client_a = socketio.Client(reconnection=False, request_timeout=5)
    client_b = socketio.Client(reconnection=False, request_timeout=5)

    @client_b.on("document-update")
    def on_document_update(data):
        received_by_b.append(data)

    try:
        client_a.connect(_collab_url(base_url), auth={"token": owner.access_token}, transports=["websocket"])
        client_b.connect(_collab_url(base_url), auth={"token": second_token}, transports=["websocket"])

        assert client_a.call("join-document", {"documentId": document_id}, timeout=5) == {"success": True}
        assert client_b.call("join-document", {"documentId": document_id}, timeout=5) == {"success": True}

        presence_response = api_client.client.get(
            f"/api/v1/collab/documents/{document_id}/presence",
            headers=owner.auth_headers,
        )
        assert presence_response.status_code == 200, presence_response.text
        assert presence_response.json()["count"] == 2

        client_a.emit(
            "document-update",
            {"documentId": document_id, "update": {"text": f"hello {api_client.run_id}"}},
        )

        api_client.poll_until(
            lambda: received_by_b,
            lambda updates: len(updates) >= 1,
            timeout_seconds=10,
            interval_seconds=0.25,
            description="collaboration update fanout to second socket client",
        )
    finally:
        if client_a.connected:
            client_a.disconnect()
        if client_b.connected:
            client_b.disconnect()


@pytest.mark.parametrize("has_read_only_link", [False, True], ids=["unshared", "read-only-link"])
def test_socketio_non_owner_cannot_join_sync_or_update(api_client, base_url, has_read_only_link):
    owner = api_client.register_user("ws-room-owner")
    other = api_client.register_user("ws-room-other")
    document = api_client.create_document(owner, "Private collaboration room", "owner content")
    document_id = document["id"]
    room = {"documentId": document_id}

    if has_read_only_link:
        share = api_client.client.post(
            f"/api/v1/documents/{document_id}/share",
            headers=owner.auth_headers,
        )
        assert share.status_code == 200, share.text
        shared = api_client.client.get(
            "/api/v1/documents/shared",
            params={"document_id": document_id, "token": share.json()["token"]},
            headers=other.auth_headers,
        )
        assert shared.status_code == 200, shared.text
        assert shared.json()["id"] == document_id

    owner_socket = socketio.Client(reconnection=False, request_timeout=5)
    other_socket = socketio.Client(reconnection=False, request_timeout=5)
    owner_updates: list[dict] = []
    other_sync: list[dict] = []
    other_history_errors: list[dict] = []
    owner_socket.on("document-update", owner_updates.append)
    other_socket.on("sync-document", other_sync.append)
    other_socket.on("history-error", other_history_errors.append)

    try:
        owner_socket.connect(_collab_url(base_url), auth={"token": owner.access_token}, transports=["websocket"])
        other_socket.connect(_collab_url(base_url), auth={"token": other.access_token}, transports=["websocket"])
        assert owner_socket.call("join-document", room, timeout=5) == {"success": True}
        assert other_socket.call("join-document", room, timeout=5) == {
            "success": False,
            "error": "Access denied",
        }

        other_socket.emit("document-update", {**room, "update": {"text": "non-owner update"}})
        other_socket.emit("request-history", room)
        api_client.poll_until(
            lambda: other_history_errors,
            description="history denial after the non-owner update",
        )
        assert other_history_errors[0]["documentId"] == document_id

        presence = api_client.client.get(
            f"/api/v1/collab/documents/{document_id}/presence",
            headers=other.auth_headers,
        )
        assert presence.status_code == 404, presence.text
        assert not other_sync
        assert not owner_updates
    finally:
        other_socket.disconnect()
        owner_socket.disconnect()
