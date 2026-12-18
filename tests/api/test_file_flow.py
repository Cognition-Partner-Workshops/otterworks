from contextlib import ExitStack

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


@pytest.mark.api_flow
def test_file_and_folder_access_requires_ownership_or_share(api_client):
    owner = api_client.register_user("file-access-owner")
    viewer = api_client.register_user("file-access-viewer")
    stranger = api_client.register_user("file-access-stranger")
    client = api_client.client

    with ExitStack() as cleanup:
        folder_paths = []
        for user in (owner, viewer):
            response = client.post(
                "/api/v1/folders",
                headers=user.auth_headers,
                json={"name": "Access test folder", "owner_id": user.id},
            )
            assert response.status_code == 201, response.text
            folder_path = f"/api/v1/folders/{response.json()['id']}"
            cleanup.callback(client.delete, folder_path, headers=user.auth_headers)
            folder_paths.append(folder_path)
        folder_path, viewer_folder_path = folder_paths
        folder_id = folder_path.rsplit("/", 1)[1]
        viewer_folder_id = viewer_folder_path.rsplit("/", 1)[1]

        response = client.post(
            "/api/v1/files/upload",
            headers=owner.auth_headers,
            files={"file": ("private.txt", b"authorization fixture", "text/plain")},
            data={"folder_id": folder_id},
        )
        assert response.status_code == 201, response.text
        file_path = f"/api/v1/files/{response.json()['file']['id']}"
        cleanup.callback(client.delete, file_path, headers=owner.auth_headers)

        reads = [file_path, f"{file_path}/download", f"{file_path}/versions"]
        mutations = [
            ("PATCH", f"{file_path}/rename", {"name": "not authorized.txt"}),
            ("PUT", f"{file_path}/move", {"folder_id": None}),
            ("POST", f"{file_path}/trash", None),
            ("POST", f"{file_path}/restore", None),
            ("POST", f"{file_path}/share", {"shared_with": stranger.id, "permission": "editor"}),
            ("DELETE", f"{file_path}/share/{stranger.id}", None),
            ("DELETE", file_path, None),
        ]
        for path in reads:
            response = client.get(path, headers=stranger.auth_headers)
            assert response.status_code == 404, (path, response.text)
            assert "url" not in response.json()
        for method, path, payload in [
            *mutations,
            ("GET", folder_path, None),
            ("PUT", folder_path, {"name": "not authorized"}),
            ("DELETE", folder_path, None),
        ]:
            response = client.request(method, path, headers=stranger.auth_headers, json=payload)
            assert response.status_code == 404, (method, path, response.text)

        response = client.put(
            f"{file_path}/move",
            headers=owner.auth_headers,
            json={"folder_id": viewer_folder_id},
        )
        assert response.status_code == 404, response.text

        response = client.post(
            f"{file_path}/share",
            headers=owner.auth_headers,
            json={"shared_with": viewer.id, "permission": "viewer", "shared_by": stranger.id},
        )
        assert response.status_code == 201, response.text
        assert response.json()["share"]["shared_by"] == owner.id
        for path in reads:
            response = client.get(path, headers=viewer.auth_headers)
            assert response.status_code == 200, (path, response.text)
        for method, path, payload in mutations:
            response = client.request(method, path, headers=viewer.auth_headers, json=payload)
            assert response.status_code == 403, (method, path, response.text)

        response = client.delete(f"{file_path}/share/{viewer.id}", headers=viewer.auth_headers)
        assert response.status_code == 204, response.text
        response = client.get(f"{file_path}/download", headers=viewer.auth_headers)
        assert response.status_code == 404, response.text
        assert "url" not in response.json()

        response = client.get(file_path, headers=owner.auth_headers)
        assert response.status_code == 200, response.text
        assert response.json()["name"] == "private.txt"
        assert response.json()["folder_id"] == folder_id
        assert response.json()["is_trashed"] is False
        response = client.get(f"{file_path}/download", headers=owner.auth_headers)
        assert response.status_code == 200, response.text
        assert response.json()["url"]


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
