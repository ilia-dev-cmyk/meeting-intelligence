from app.repositories.user import UserRepository
from tests.conftest import API, auth_headers, create_admin, seed_file_and_meeting


async def _seed_finished(db, user, cost=0.05, proc=12.5):
    _, meeting = await seed_file_and_meeting(db, user)
    meeting.processing_seconds = proc
    meeting.cost_usd = cost
    await db.commit()
    return meeting


async def test_overview_user_scope(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    await _seed_finished(db, user)

    response = await client.get(f"{API}/dashboard/overview", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total_meetings"] == 1
    assert body["finished"] == 1
    assert body["total_files"] == 1
    assert body["total_processing_seconds"] == 12.5
    assert body["avg_processing_seconds"] == 12.5
    assert body["total_cost_usd"] == 0.05
    assert body["storage_bytes"] == 2048
    assert body["total_users"] is None  # personal scope


async def test_overview_admin_scope_includes_users(client, db):
    admin = await create_admin(db)
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    await _seed_finished(db, user)

    login = await client.post(
        f"{API}/auth/login", json={"email": "admin@example.com", "password": "adminpass123"}
    )
    admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = await client.get(f"{API}/dashboard/overview", headers=admin_headers)
    assert response.json()["total_users"] == 2
    assert response.json()["total_meetings"] == 1
    assert admin.email == "admin@example.com"


async def test_timeseries(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    await _seed_finished(db, user)

    response = await client.get(f"{API}/dashboard/timeseries?days=30", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["days"] == 30
    assert len(body["points"]) == 1
    assert body["points"][0]["files"] == 1
    assert body["points"][0]["cost_usd"] == 0.05
