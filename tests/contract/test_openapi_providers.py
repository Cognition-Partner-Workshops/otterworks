from functools import cache

import pytest
import requests
from openapi_core import OpenAPI
from openapi_core.contrib.requests import RequestsOpenAPIRequest, RequestsOpenAPIResponse

from tests.contract.test_shared_schemas import OPENAPI_SPECS, SHARED


PORTS = {"document": 8083, "notification": 8086, "search": 8087}


@cache
def contract(service):
    return OpenAPI.from_file_path(SHARED / "openapi" / f"{service}-service.yaml")


def call(service, status, method, path, *, valid_request=True, **kwargs):
    spec = contract(service)
    with requests.Session() as session:
        request = session.prepare_request(
            requests.Request(method, f"http://localhost:{PORTS[service]}{path}", **kwargs)
        )
        api_request = RequestsOpenAPIRequest(request)
        if valid_request:
            spec.validate_request(api_request)
        response = session.send(request, timeout=10, allow_redirects=False)
        assert response.status_code == status, response.text
        spec.validate_response(api_request, RequestsOpenAPIResponse(response))
        return response


@pytest.mark.parametrize("service", PORTS)
def test_provider_health_matches_shared_openapi(service):
    assert call(service, 200, "GET", "/health").json()["service"] == f"{service}-service"


def test_every_openapi_spec_has_a_provider_probe():
    assert set(OPENAPI_SPECS) == {SHARED / "openapi" / f"{service}-service.yaml" for service in PORTS}


def test_document_client_requests_and_provider_responses(api_client):
    user = api_client.register_user("document-contract")
    headers = user.auth_headers
    payload = {"title": "Contract document", "content": "Contract content"}
    document = call("document", 201, "POST", "/api/v1/documents/", headers=headers, json=payload).json()
    api_client.created_documents.append(document["id"])
    path = f"/api/v1/documents/{document['id']}"
    fetched = call("document", 200, "GET", path, headers=headers).json()
    assert {key: fetched[key] for key in payload} == payload
    call("document", 422, "POST", "/api/v1/documents/", headers=headers, json={}, valid_request=False)
    call("document", 204, "DELETE", path, headers=headers)
    api_client.created_documents.remove(document["id"])
    call("document", 404, "GET", path, headers=headers)


def test_search_client_requests_and_provider_responses(api_client):
    user = api_client.register_user("search-contract")
    headers = {"X-User-ID": user.id}
    call("search", 200, "GET", "/health/ready")
    path = "/api/v1/search/"
    assert call("search", 200, "GET", path, params={"q": "contract"}, headers=headers).json()["query"] == "contract"
    call("search", 400, "GET", path, headers=headers, valid_request=False)
    call("search", 200, "POST", "/api/v1/search/advanced", json={"q": "contract"}, headers=headers)


def test_notification_client_requests_and_provider_responses(api_client):
    user = api_client.register_user("notification-contract")
    headers = {"X-User-ID": user.id}
    path = "/api/v1/notifications"
    assert call("notification", 200, "GET", path, headers=headers).json()["data"] == []
    call("notification", 400, "GET", path)
    assert call("notification", 200, "GET", path + "/unread-count", headers=headers).json()["unreadCount"] == 0
    request = {"userId": user.id, "eventType": "file_shared", "channels": ["IN_APP"]}
    call("notification", 204, "PUT", "/api/v1/preferences", json=request, headers=headers)
    preferences = call("notification", 200, "GET", "/api/v1/preferences", headers=headers).json()
    assert preferences["channels"][request["eventType"]] == request["channels"]
