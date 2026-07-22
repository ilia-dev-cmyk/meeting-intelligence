from app.config import Settings, get_settings
from tests.conftest import API, auth_headers


def _wav(size=64):
    return b"RIFF" + b"\x00" * size


async def test_upload_success_enqueues_pipeline(client, app):
    headers, _ = await auth_headers(client)
    response = await client.post(
        f"{API}/files",
        files={"upload": ("standup.wav", _wav(), "audio/wav")},
        headers=headers,
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert body["file"]["original_filename"] == "standup.wav"
    assert body["meeting_id"] in app.state.enqueued


async def test_upload_requires_auth(client):
    response = await client.post(
        f"{API}/files", files={"upload": ("a.wav", _wav(), "audio/wav")}
    )
    assert response.status_code == 401


async def test_upload_rejects_bad_extension(client):
    headers, _ = await auth_headers(client)
    response = await client.post(
        f"{API}/files",
        files={"upload": ("virus.exe", _wav(), "application/octet-stream")},
        headers=headers,
    )
    assert response.status_code == 422
    assert "Unsupported" in response.json()["detail"]


async def test_upload_rejects_oversized(client, app):
    headers, _ = await auth_headers(client)
    app.dependency_overrides[get_settings] = lambda: Settings(max_upload_size_mb=0)
    try:
        response = await client.post(
            f"{API}/files",
            files={"upload": ("big.wav", b"x" * 2048, "audio/wav")},
            headers=headers,
        )
        assert response.status_code == 413
    finally:
        app.dependency_overrides.pop(get_settings, None)


async def test_list_files_isolated_per_user(client, app):
    headers_a, _ = await auth_headers(client, email="a@example.com")
    await client.post(
        f"{API}/files", files={"upload": ("a.wav", _wav(), "audio/wav")}, headers=headers_a
    )
    headers_b, _ = await auth_headers(client, email="b@example.com")

    mine = await client.get(f"{API}/files", headers=headers_a)
    assert mine.json()["total"] == 1
    theirs = await client.get(f"{API}/files", headers=headers_b)
    assert theirs.json()["total"] == 0


async def test_file_detail_presigned_url(client, fake_storage):
    headers, _ = await auth_headers(client)
    upload = await client.post(
        f"{API}/files", files={"upload": ("m.mp4", b"video-bytes", "video/mp4")}, headers=headers
    )
    file_id = upload.json()["file"]["id"]
    detail = await client.get(f"{API}/files/{file_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["download_url"].startswith("fake://presigned/")
    assert detail.json()["meeting_id"] == upload.json()["meeting_id"]


async def test_file_detail_not_found(client):
    headers, _ = await auth_headers(client)
    response = await client.get(
        f"{API}/files/00000000-0000-0000-0000-000000000000", headers=headers
    )
    assert response.status_code == 404


async def test_delete_file(client, fake_storage):
    headers, _ = await auth_headers(client)
    upload = await client.post(
        f"{API}/files", files={"upload": ("x.wav", _wav(), "audio/wav")}, headers=headers
    )
    file_id = upload.json()["file"]["id"]
    assert (await client.delete(f"{API}/files/{file_id}", headers=headers)).status_code == 204
    assert fake_storage.deleted  # object removed from storage
    assert (await client.get(f"{API}/files/{file_id}", headers=headers)).status_code == 404


async def test_delete_other_users_file_forbidden(client):
    headers_a, _ = await auth_headers(client, email="owner@example.com")
    upload = await client.post(
        f"{API}/files", files={"upload": ("x.wav", _wav(), "audio/wav")}, headers=headers_a
    )
    headers_b, _ = await auth_headers(client, email="intruder@example.com")
    response = await client.delete(f"{API}/files/{upload.json()['file']['id']}", headers=headers_b)
    assert response.status_code == 404
