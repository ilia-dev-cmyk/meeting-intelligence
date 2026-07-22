from tests.conftest import API, auth_headers, login_user, register_user


async def test_register_and_me(client):
    response = await register_user(client)
    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0

    me = await client.get(
        f"{API}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
    )
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"
    assert me.json()["role"] == "user"


async def test_register_duplicate_email_conflict(client):
    await register_user(client)
    response = await register_user(client)
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


async def test_register_weak_password_validation(client):
    response = await register_user(client, password="short")
    assert response.status_code == 422


async def test_login_wrong_password(client):
    await register_user(client)
    response = await login_user(client, password="wrongpass99")
    assert response.status_code == 401


async def test_login_unknown_email(client):
    response = await login_user(client, email="ghost@example.com")
    assert response.status_code == 401


async def test_refresh_rotation_and_reuse(client):
    _, tokens = await auth_headers(client)
    first = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert first.status_code == 200
    new_pair = first.json()
    assert new_pair["access_token"] != tokens["access_token"]

    # the rotated-out token must no longer work
    reuse = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reuse.status_code == 401


async def test_refresh_garbage_token(client):
    response = await client.post(f"{API}/auth/refresh", json={"refresh_token": "nope"})
    assert response.status_code == 401


async def test_logout_revokes_refresh(client):
    headers, tokens = await auth_headers(client)
    response = await client.post(
        f"{API}/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers=headers,
    )
    assert response.status_code == 204
    again = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert again.status_code == 401


async def test_me_requires_token(client):
    assert (await client.get(f"{API}/auth/me")).status_code == 401
    bad = await client.get(
        f"{API}/auth/me", headers={"Authorization": "Bearer garbage-token"}
    )
    assert bad.status_code == 401


async def test_update_profile(client):
    headers, _ = await auth_headers(client)
    response = await client.patch(
        f"{API}/auth/me", json={"full_name": "New Name"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "New Name"


async def test_change_password_flow(client):
    headers, tokens = await auth_headers(client)

    wrong = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": "nope", "new_password": "newpassword123"},
        headers=headers,
    )
    assert wrong.status_code == 401

    ok = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": "password123", "new_password": "newpassword123"},
        headers=headers,
    )
    assert ok.status_code == 204

    # all refresh tokens revoked
    refresh = await client.post(
        f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refresh.status_code == 401

    # new password works
    assert (await login_user(client, password="newpassword123")).status_code == 200
