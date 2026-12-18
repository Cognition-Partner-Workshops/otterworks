from dataclasses import replace

import pytest

from app.config import AuthConfig


@pytest.fixture
def app_config(app_config):
    return replace(app_config, auth=AuthConfig(
        gateway_token="gateway-test-token", service_token="internal-test-token"
    ))


@pytest.mark.parametrize("token", [None, "wrong"])
def test_direct_user_header_is_rejected(client, token):
    headers = {"X-User-ID": "spoofed-user"}
    if token is not None:
        headers["X-Gateway-Backend-Token"] = token
    assert client.get("/api/v1/search/?q=test", headers=headers).status_code == 401


def test_gateway_identity_scopes_search(client, mock_meilisearch_client):
    response = client.get("/api/v1/search/?q=test", headers={
        "X-Gateway-Backend-Token": "gateway-test-token",
        "X-User-ID": "gateway-user",
    })
    assert response.status_code == 200
    index = mock_meilisearch_client.index.return_value
    assert index.search.called
    for call in index.search.call_args_list:
        assert 'owner_id = "gateway-user"' in call.args[1]["filter"]


def test_internal_service_token_does_not_assert_gateway_identity(client, mock_meilisearch_client):
    response = client.get("/api/v1/search/?q=test", headers={
        "Authorization": "Bearer internal-test-token",
        "X-User-ID": "spoofed-user",
    })
    assert response.status_code == 200
    index = mock_meilisearch_client.index.return_value
    assert index.search.called
    for call in index.search.call_args_list:
        assert not call.args[1].get("filter")
