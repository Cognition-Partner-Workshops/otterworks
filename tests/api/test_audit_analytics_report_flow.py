import pytest


pytestmark = pytest.mark.api_flow


def test_audit_event_query_reports_export_and_archive(api_client):
    user = api_client.register_user("audit-flow")
    resource_id = f"resource-{api_client.run_id}"

    create_response = api_client.client.post(
        "/api/v1/audit/events",
        headers=user.auth_headers,
        json={
            "userId": user.id,
            "action": "create",
            "resourceType": "document",
            "resourceId": resource_id,
            "details": {"source": "api-flow-test"},
        },
    )
    assert create_response.status_code == 201, create_response.text
    event = create_response.json()
    event_id = event["id"]

    get_response = api_client.client.get(f"/api/v1/audit/events/{event_id}", headers=user.auth_headers)
    assert get_response.status_code == 200, get_response.text

    query_response = api_client.client.get(
        "/api/v1/audit/events",
        headers=user.auth_headers,
        params={"user_id": user.id, "action": "create", "page": 1, "size": 10},
    )
    assert query_response.status_code == 200, query_response.text
    assert query_response.json()["total"] >= 1

    history_response = api_client.client.get(
        f"/api/v1/audit/resources/{resource_id}/history",
        headers=user.auth_headers,
    )
    assert history_response.status_code == 200, history_response.text

    user_report_response = api_client.client.get(
        f"/api/v1/audit/reports/user/{user.id}",
        headers=user.auth_headers,
        params={"period": "30d"},
    )
    assert user_report_response.status_code == 200, user_report_response.text

    # Audit data is scoped to the caller: unauthenticated and cross-user requests are refused.
    unauth_events = api_client.client.get("/api/v1/audit/events")
    assert unauth_events.status_code == 401, unauth_events.text

    other_user = api_client.register_user("audit-flow-other")
    cross_user_report = api_client.client.get(
        f"/api/v1/audit/reports/user/{user.id}",
        headers=other_user.auth_headers,
        params={"period": "30d"},
    )
    assert cross_user_report.status_code == 403, cross_user_report.text

    cross_user_event = api_client.client.get(
        f"/api/v1/audit/events/{event_id}", headers=other_user.auth_headers
    )
    assert cross_user_event.status_code == 404, cross_user_event.text

    cross_user_query = api_client.client.get(
        "/api/v1/audit/events",
        headers=other_user.auth_headers,
        params={"user_id": user.id},
    )
    assert cross_user_query.status_code == 403, cross_user_query.text

    unscoped_other_query = api_client.client.get(
        "/api/v1/audit/events",
        headers=other_user.auth_headers,
        params={"page": 1, "size": 50},
    )
    assert unscoped_other_query.status_code == 200, unscoped_other_query.text
    assert all(e["id"] != event_id for e in unscoped_other_query.json().get("events", []))

    other_history = api_client.client.get(
        f"/api/v1/audit/resources/{resource_id}/history",
        headers=other_user.auth_headers,
    )
    assert other_history.status_code == 200, other_history.text
    assert all(e["id"] != event_id for e in other_history.json().get("events", []))

    before_forged_total = api_client.client.get(
        "/api/v1/audit/events",
        headers=user.auth_headers,
        params={"user_id": user.id, "page": 1, "size": 10},
    ).json()["total"]

    forged_event = api_client.client.post(
        "/api/v1/audit/events",
        headers=other_user.auth_headers,
        json={"userId": user.id, "action": "create", "resourceType": "document", "resourceId": resource_id},
    )
    assert forged_event.status_code == 403, forged_event.text

    after_forged_total = api_client.client.get(
        "/api/v1/audit/events",
        headers=user.auth_headers,
        params={"user_id": user.id, "page": 1, "size": 10},
    ).json()["total"]
    assert after_forged_total == before_forged_total

    # Org-wide reports, export, archive and archive reads are admin-only; a self-registered USER is refused.
    compliance_response = api_client.client.get(
        "/api/v1/audit/reports/compliance",
        headers=user.auth_headers,
        params={"period": "30d"},
    )
    assert compliance_response.status_code == 403, compliance_response.text

    export_response = api_client.client.get(
        "/api/v1/audit/export",
        headers=user.auth_headers,
        params={"format": "json"},
    )
    assert export_response.status_code == 403, export_response.text

    archive_response = api_client.client.post("/api/v1/audit/archive", headers=user.auth_headers)
    assert archive_response.status_code == 403, archive_response.text

    archive_read_response = api_client.client.get(
        f"/api/v1/audit/archive/{resource_id}", headers=user.auth_headers
    )
    assert archive_read_response.status_code == 403, archive_read_response.text


def test_analytics_event_ingestion_queries_and_export(api_client):
    user = api_client.register_user("analytics-flow")
    resource_id = f"analytics-resource-{api_client.run_id}"

    track_response = api_client.client.post(
        "/api/v1/analytics/events",
        headers=user.auth_headers,
        json={
            "eventType": "document_viewed",
            "userId": user.id,
            "resourceId": resource_id,
            "resourceType": "document",
            "metadata": {"source": "api-flow-test"},
        },
    )
    assert track_response.status_code in {200, 201, 202}, track_response.text

    dashboard_response = api_client.client.get(
        "/api/v1/analytics/dashboard",
        headers=user.auth_headers,
        params={"period": "7d"},
    )
    assert dashboard_response.status_code == 200, dashboard_response.text

    activity_response = api_client.client.get(
        f"/api/v1/analytics/users/{user.id}/activity",
        headers=user.auth_headers,
    )
    assert activity_response.status_code == 200, activity_response.text

    document_stats_response = api_client.client.get(
        f"/api/v1/analytics/documents/{resource_id}/stats",
        headers=user.auth_headers,
    )
    assert document_stats_response.status_code == 200, document_stats_response.text

    top_content_response = api_client.client.get(
        "/api/v1/analytics/top-content",
        headers=user.auth_headers,
        params={"type": "documents", "period": "7d", "limit": 5},
    )
    assert top_content_response.status_code == 200, top_content_response.text

    active_users_response = api_client.client.get(
        "/api/v1/analytics/active-users",
        headers=user.auth_headers,
        params={"period": "daily"},
    )
    assert active_users_response.status_code == 200, active_users_response.text

    storage_response = api_client.client.get(
        "/api/v1/analytics/storage",
        headers=user.auth_headers,
        params={"user_id": user.id},
    )
    assert storage_response.status_code == 200, storage_response.text

    export_response = api_client.client.get(
        "/api/v1/analytics/export",
        headers=user.auth_headers,
        params={"format": "json", "period": "7d"},
    )
    assert export_response.status_code == 200, export_response.text


def test_report_generation_lifecycle_and_gateway_route(api_client):
    user = api_client.register_user("report-flow")

    create_response = api_client.client.post(
        "/api/v1/reports",
        headers=user.auth_headers,
        json={
            "reportName": f"API Flow Report {api_client.run_id}",
            "category": "USAGE_ANALYTICS",
            "reportType": "CSV",
            "requestedBy": user.id,
            "dateFrom": api_client.iso_time(-7),
            "dateTo": api_client.iso_time(),
            "parameters": {"source": "api-flow-test"},
        },
    )
    api_client.assert_gateway_route_available(create_response, "/api/v1/reports")
    assert create_response.status_code == 202, create_response.text
    report = create_response.json()
    report_id = report["id"]
    api_client.created_reports.append(report_id)

    get_response = api_client.client.get(f"/api/v1/reports/{report_id}", headers=user.auth_headers)
    assert get_response.status_code == 200, get_response.text

    list_response = api_client.client.get(
        "/api/v1/reports",
        headers=user.auth_headers,
        params={"userId": user.id},
    )
    assert list_response.status_code == 200, list_response.text

    download_response = api_client.client.get(
        f"/api/v1/reports/{report_id}/download",
        headers=user.auth_headers,
    )
    assert download_response.status_code in {200, 202, 404, 409}, download_response.text

    delete_response = api_client.client.delete(f"/api/v1/reports/{report_id}", headers=user.auth_headers)
    assert delete_response.status_code == 204, delete_response.text
    api_client.created_reports.remove(report_id)

    invalid_report = api_client.client.post(
        "/api/v1/reports",
        headers=user.auth_headers,
        json={"category": "USAGE_ANALYTICS", "reportType": "CSV", "requestedBy": user.id},
    )
    assert invalid_report.status_code in {400, 422}
