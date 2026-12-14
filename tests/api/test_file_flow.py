import pytest


pytestmark = pytest.mark.api_flow


def test_file_folder_upload_lifecycle_share_and_download(api_client):
    owner = api_client.register_user("file-owner")
    collaborator = api_client.register_user("file-collaborator")

    folder_response = api_client.client.post(
        "/api/v1/folders",
        headers=owner.auth_headers,
        json={"name": f"Flow Folder {api_client.run_id}", "owner_id": owner.id},
    )
    api_client.assert_gateway_route_available(folder_response, "/api/v1/folders")
    assert folder_response.status_code == 201, folder_response.text
    folder = folder_response.json()
    api_client.created_folders.append(folder["id"])

    upload_response = api_client.client.post(
        "/api/v1/files/upload",
        headers=owner.auth_headers,
        files={"file": ("flow.txt", b"hello file flow", "text/plain")},
        data={"folder_id": folder["id"]},
    )
    assert upload_response.status_code == 201, upload_response.text
    file_metadata = upload_response.json()["file"]
    file_id = file_metadata["id"]
    api_client.created_files.append(file_id)
    assert file_metadata["owner_id"] == owner.id
    assert file_metadata["folder_id"] == folder["id"]
    assert file_metadata["version"] == 1

    list_response = api_client.client.get(
        "/api/v1/files",
        headers=owner.auth_headers,
        params={"owner_id": owner.id, "page": 1, "page_size": 10},
    )
    assert list_response.status_code == 200, list_response.text
    assert any(item["id"] == file_id for item in list_response.json()["files"])

    get_response = api_client.client.get(f"/api/v1/files/{file_id}", headers=owner.auth_headers)
    assert get_response.status_code == 200, get_response.text
    assert get_response.json()["id"] == file_id

    download_response = api_client.client.get(
        f"/api/v1/files/{file_id}/download",
        headers=owner.auth_headers,
    )
    assert download_response.status_code == 200, download_response.text
    assert download_response.json()["url"]

    versions_response = api_client.client.get(
        f"/api/v1/files/{file_id}/versions",
        headers=owner.auth_headers,
    )
    assert versions_response.status_code == 200, versions_response.text
    assert versions_response.json()["versions"][0]["version"] == 1

    share_response = api_client.client.post(
        f"/api/v1/files/{file_id}/share",
        headers=owner.auth_headers,
        json={
            "shared_with": collaborator.id,
            "permission": "viewer",
            "shared_by": owner.id,
        },
    )
    assert share_response.status_code == 201, share_response.text
    assert share_response.json()["share"]["shared_with"] == collaborator.id

    trash_response = api_client.client.post(f"/api/v1/files/{file_id}/trash", headers=owner.auth_headers)
    assert trash_response.status_code == 200, trash_response.text
    assert trash_response.json()["is_trashed"] is True

    restore_response = api_client.client.post(f"/api/v1/files/{file_id}/restore", headers=owner.auth_headers)
    assert restore_response.status_code == 200, restore_response.text
    assert restore_response.json()["is_trashed"] is False

    move_response = api_client.client.put(
        f"/api/v1/files/{file_id}/move",
        headers=owner.auth_headers,
        json={"folder_id": None},
    )
    assert move_response.status_code == 200, move_response.text
    assert move_response.json()["folder_id"] is None

    delete_file_response = api_client.client.delete(f"/api/v1/files/{file_id}", headers=owner.auth_headers)
    assert delete_file_response.status_code == 204, delete_file_response.text
    api_client.created_files.remove(file_id)

    deleted_get_response = api_client.client.get(f"/api/v1/files/{file_id}", headers=owner.auth_headers)
    assert deleted_get_response.status_code == 404

    delete_folder_response = api_client.client.delete(
        f"/api/v1/folders/{folder['id']}",
        headers=owner.auth_headers,
    )
    assert delete_folder_response.status_code == 204, delete_folder_response.text
    api_client.created_folders.remove(folder["id"])


@pytest.mark.gap_revealer
def test_file_validation_and_route_gaps(api_client):
    owner = api_client.register_user("file-validation")

    empty_upload_response = api_client.client.post(
        "/api/v1/files/upload",
        headers=owner.auth_headers,
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty_upload_response.status_code in {400, 422}

    missing_owner_upload = api_client.client.post(
        "/api/v1/files/upload",
        files={"file": ("no-owner.txt", b"body", "text/plain")},
    )
    assert missing_owner_upload.status_code in {400, 401, 403}

    invalid_file_id = api_client.client.get("/api/v1/files/not-a-uuid", headers=owner.auth_headers)
    assert invalid_file_id.status_code in {400, 422}

    folder_route_response = api_client.client.post(
        "/api/v1/folders",
        headers=owner.auth_headers,
        json={"name": "route probe", "owner_id": owner.id},
    )
    api_client.assert_gateway_route_available(folder_route_response, "/api/v1/folders")


def test_other_users_cannot_reach_files_or_folders_by_id(api_client):
    owner = api_client.register_user("file-authz-owner")
    viewer = api_client.register_user("file-authz-viewer")
    attacker = api_client.register_user("file-authz-attacker")
    client = api_client.client

    folder_response = client.post(
        "/api/v1/folders",
        headers=owner.auth_headers,
        json={"name": f"Private {api_client.run_id}"},
    )
    assert folder_response.status_code == 201, folder_response.text
    folder_id = folder_response.json()["id"]
    api_client.created_folders.append(folder_id)
    assert folder_response.json()["owner_id"] == owner.id

    upload_response = client.post(
        "/api/v1/files/upload",
        headers=owner.auth_headers,
        files={"file": ("private.txt", b"owner only", "text/plain")},
        data={"folder_id": folder_id},
    )
    assert upload_response.status_code == 201, upload_response.text
    file_id = upload_response.json()["file"]["id"]
    api_client.created_files.append(file_id)

    share_response = client.post(
        f"/api/v1/files/{file_id}/share",
        headers=owner.auth_headers,
        json={"shared_with": viewer.id, "permission": "viewer"},
    )
    assert share_response.status_code == 201, share_response.text
    assert share_response.json()["share"]["shared_by"] == owner.id

    file_url = f"/api/v1/files/{file_id}"
    folder_url = f"/api/v1/folders/{folder_id}"
    grant_self = {"shared_with": attacker.id, "permission": "editor", "shared_by": owner.id}
    attacks = [
        ("GET", file_url, None),
        ("GET", f"{file_url}/download", None),
        ("GET", f"{file_url}/versions", None),
        ("PATCH", f"{file_url}/rename", {"name": "pwned.txt"}),
        ("PUT", f"{file_url}/move", {"folder_id": None}),
        ("POST", f"{file_url}/share", grant_self),
        ("DELETE", f"{file_url}/share/{viewer.id}", None),
        ("POST", f"{file_url}/trash", None),
        ("POST", f"{file_url}/restore", None),
        ("DELETE", file_url, None),
        ("GET", folder_url, None),
        ("PUT", folder_url, {"name": "pwned"}),
        ("DELETE", folder_url, None),
        ("POST", "/api/v1/folders", {"name": "nested", "parent_id": folder_id}),
    ]
    for method, url, body in attacks:
        response = client.request(method, url, headers=attacker.auth_headers, json=body)
        assert response.status_code == 404, f"{method} {url}: {response.status_code} {response.text}"

    forged_owner = client.post(
        "/api/v1/folders",
        headers=attacker.auth_headers,
        json={"name": "Shared invoices - upload here", "owner_id": owner.id},
    )
    assert forged_owner.status_code == 403, forged_owner.text

    # A viewer share allows reading, and nothing else.
    for url in (file_url, f"{file_url}/download", f"{file_url}/versions"):
        assert client.get(url, headers=viewer.auth_headers).status_code == 200, url
    upgrade = client.post(
        f"{file_url}/share",
        headers=viewer.auth_headers,
        json={"shared_with": viewer.id, "permission": "editor"},
    )
    assert upgrade.status_code == 404, upgrade.text
    assert client.delete(file_url, headers=viewer.auth_headers).status_code == 404

    # The owner's records are untouched.
    metadata = client.get(file_url, headers=owner.auth_headers)
    assert metadata.status_code == 200, metadata.text
    assert metadata.json()["name"] == "private.txt"
    assert metadata.json()["folder_id"] == folder_id
    assert [share["shared_with"] for share in metadata.json()["shared_with"]] == [viewer.id]
    assert client.get(folder_url, headers=owner.auth_headers).json()["name"].startswith("Private")
