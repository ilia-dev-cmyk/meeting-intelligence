import uuid

from app.repositories.user import UserRepository
from tests.conftest import API, auth_headers, create_admin, seed_file_and_meeting

ADMIN_LOGIN = {"email": "admin@example.com", "password": "adminpass123"}


async def _admin_headers(client, db):
    await create_admin(db)
    login = await client.post(f"{API}/auth/login", json=ADMIN_LOGIN)
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def test_admin_endpoints_forbidden_for_regular_user(client):
    headers, _ = await auth_headers(client)
    assert (await client.get(f"{API}/admin/users", headers=headers)).status_code == 403
    assert (await client.get(f"{API}/admin/files", headers=headers)).status_code == 403
    assert (await client.get(f"{API}/admin/logs", headers=headers)).status_code == 403


async def test_admin_lists_users_and_files(client, db):
    headers_admin = await _admin_headers(client, db)
    user_headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    await seed_file_and_meeting(db, user)
    await client.post(
        f"{API}/files",
        files={"upload": ("meeting.wav", b"RIFF-data", "audio/wav")},
        headers=user_headers,
    )

    users = await client.get(f"{API}/admin/users", headers=headers_admin)
    assert users.json()["total"] == 2
    emails = {u["email"] for u in users.json()["items"]}
    assert {"admin@example.com", "user@example.com"} <= emails

    files = await client.get(f"{API}/admin/files", headers=headers_admin)
    assert files.json()["total"] == 2
    assert files.json()["items"][0]["owner_email"] == "user@example.com"


async def test_admin_change_role_promotes_user(client, db):
    headers_admin = await _admin_headers(client, db)
    user_headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")

    response = await client.patch(
        f"{API}/admin/users/{user.id}", json={"role": "admin"}, headers=headers_admin
    )
    assert response.status_code == 200
    # RBAC is enforced from the database (source of truth), so promotion is
    # effective immediately - even for tokens issued before the change.
    assert (await client.get(f"{API}/admin/users", headers=user_headers)).status_code == 200


async def test_admin_deactivate_user_blocks_access(client, db):
    headers_admin = await _admin_headers(client, db)
    user_headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")

    response = await client.patch(
        f"{API}/admin/users/{user.id}", json={"is_active": False}, headers=headers_admin
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    # token still valid cryptographically, but account is deactivated
    assert (await client.get(f"{API}/auth/me", headers=user_headers)).status_code == 403


async def test_admin_cannot_self_demote_or_delete(client, db):
    headers_admin = await _admin_headers(client, db)
    admin = await UserRepository(db).get_by_email("admin@example.com")

    self_demote = await client.patch(
        f"{API}/admin/users/{admin.id}", json={"role": "user"}, headers=headers_admin
    )
    assert self_demote.status_code == 409
    self_deactivate = await client.patch(
        f"{API}/admin/users/{admin.id}", json={"is_active": False}, headers=headers_admin
    )
    assert self_deactivate.status_code == 409
    self_delete = await client.delete(f"{API}/admin/users/{admin.id}", headers=headers_admin)
    assert self_delete.status_code == 409


async def test_admin_patch_missing_user_404(client, db):
    headers_admin = await _admin_headers(client, db)
    response = await client.patch(
        f"{API}/admin/users/{uuid.uuid4()}", json={"role": "admin"}, headers=headers_admin
    )
    assert response.status_code == 404


async def test_admin_delete_user(client, db):
    headers_admin = await _admin_headers(client, db)
    await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")

    assert (await client.delete(f"{API}/admin/users/{user.id}", headers=headers_admin)).status_code == 204
    users = await client.get(f"{API}/admin/users", headers=headers_admin)
    assert users.json()["total"] == 1


async def test_admin_delete_file(client, db, fake_storage):
    headers_admin = await _admin_headers(client, db)
    user_headers, _ = await auth_headers(client)
    upload = await client.post(
        f"{API}/files",
        files={"upload": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
        headers=user_headers,
    )
    file_id = upload.json()["file"]["id"]
    assert (
        await client.delete(f"{API}/admin/files/{file_id}", headers=headers_admin)
    ).status_code == 204
    files = await client.get(f"{API}/admin/files", headers=headers_admin)
    assert files.json()["total"] == 0


async def test_admin_audit_logs_recorded_and_filterable(client, db):
    headers_admin = await _admin_headers(client, db)
    await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    await client.patch(
        f"{API}/admin/users/{user.id}", json={"is_active": False}, headers=headers_admin
    )

    logs = await client.get(f"{API}/admin/logs", headers=headers_admin)
    assert logs.json()["total"] >= 3  # register + logins + admin action
    actions = {log["action"] for log in logs.json()["items"]}
    assert "admin.user_update" in actions
    assert "auth.register" in actions

    filtered = await client.get(
        f"{API}/admin/logs?action=admin.user_update", headers=headers_admin
    )
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["meta"]["changes"]
