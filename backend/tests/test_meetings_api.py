from app.repositories.user import UserRepository
from tests.conftest import API, auth_headers, seed_file_and_meeting


async def test_list_and_detail(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)

    listing = await client.get(f"{API}/meetings", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    detail = await client.get(f"{API}/meetings/{meeting.id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "finished"
    assert body["title"] == "Demo meeting"
    assert body["original_filename"].endswith(".wav")


async def test_list_filter_by_status(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    await seed_file_and_meeting(db, user, status="finished", title="Done")
    await seed_file_and_meeting(db, user, status="queued", title="Pending")

    finished = await client.get(f"{API}/meetings?status=finished", headers=headers)
    assert finished.json()["total"] == 1
    queued = await client.get(f"{API}/meetings?status=queued", headers=headers)
    assert queued.json()["items"][0]["title"] == "Pending"


async def test_transcript_and_status(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)
    meeting.transcript = "Hello world transcript"
    await db.commit()

    transcript = await client.get(f"{API}/meetings/{meeting.id}/transcript", headers=headers)
    assert transcript.json()["transcript"] == "Hello world transcript"

    status = await client.get(f"{API}/meetings/{meeting.id}/status", headers=headers)
    assert status.json()["status"] == "finished"
    assert status.json()["progress"] == 100


async def test_meeting_not_found_and_isolation(client, db):
    headers_a, _ = await auth_headers(client, email="one@example.com")
    user = await UserRepository(db).get_by_email("one@example.com")
    _, meeting = await seed_file_and_meeting(db, user)

    headers_b, _ = await auth_headers(client, email="two@example.com")
    assert (await client.get(f"{API}/meetings/{meeting.id}", headers=headers_b)).status_code == 404
    assert (
        await client.get(f"{API}/meetings/00000000-0000-0000-0000-000000000000", headers=headers_b)
    ).status_code == 404


async def test_reprocess_requeues(client, db, app):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)

    response = await client.post(f"{API}/meetings/{meeting.id}/reprocess", headers=headers)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert str(meeting.id) in app.state.enqueued
