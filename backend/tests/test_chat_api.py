import uuid

from app.models.chunk import TranscriptChunk
from app.repositories.user import UserRepository
from app.services.embeddings import HashEmbeddingProvider
from tests.conftest import API, auth_headers, seed_file_and_meeting


async def _seed_chunks(db, owner, meeting):
    texts = [
        "Ali promised to deliver the quarterly report by Friday.",
        "The marketing budget and pricing page were discussed.",
        "Two tasks are still pending: onboarding emails and invoices.",
    ]
    embedder = HashEmbeddingProvider()
    vectors = await embedder.embed(texts)
    for idx, (text, vector) in enumerate(zip(texts, vectors, strict=True)):
        db.add(
            TranscriptChunk(
                meeting_id=meeting.id,
                owner_id=owner.id,
                chunk_index=idx,
                text=text,
                token_count=len(text) // 4,
                embedding=vector,
            )
        )
    await db.commit()


async def test_chat_query_with_rag_sources(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)
    await _seed_chunks(db, user, meeting)

    response = await client.post(
        f"{API}/chat/query",
        json={"question": "What did Ali promise and by when is the deadline?"},
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer"]
    assert len(body["sources"]) >= 1
    assert body["sources"][0]["meeting_title"] == "Demo meeting"

    # messages persisted
    messages = await client.get(
        f"{API}/chat/sessions/{body['session_id']}/messages", headers=headers
    )
    assert messages.json()["total"] == 2


async def test_chat_query_scoped_to_empty_meeting_returns_fallback(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)

    response = await client.post(
        f"{API}/chat/query",
        json={"question": "Any deadlines?", "meeting_id": str(meeting.id)},
        headers=headers,
    )
    assert response.status_code == 200
    assert "couldn't find" in response.json()["answer"]
    assert response.json()["sources"] == []


async def test_chat_query_reuses_session(client, db):
    headers, _ = await auth_headers(client)
    user = await UserRepository(db).get_by_email("user@example.com")
    _, meeting = await seed_file_and_meeting(db, user)
    await _seed_chunks(db, user, meeting)

    first = await client.post(
        f"{API}/chat/query", json={"question": "pending tasks?"}, headers=headers
    )
    session_id = first.json()["session_id"]
    second = await client.post(
        f"{API}/chat/query",
        json={"question": "what did Ali say?", "session_id": session_id},
        headers=headers,
    )
    assert second.status_code == 200
    messages = await client.get(f"{API}/chat/sessions/{session_id}/messages", headers=headers)
    assert messages.json()["total"] == 4


async def test_chat_query_unknown_session_404(client):
    headers, _ = await auth_headers(client)
    response = await client.post(
        f"{API}/chat/query",
        json={"question": "hi", "session_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert response.status_code == 404


async def test_sessions_crud_and_isolation(client, db):
    headers, _ = await auth_headers(client)
    created = await client.post(
        f"{API}/chat/sessions", json={"title": "My research"}, headers=headers
    )
    assert created.status_code == 201

    listing = await client.get(f"{API}/chat/sessions", headers=headers)
    assert listing.json()["total"] == 1

    other_headers, _ = await auth_headers(client, email="other@example.com")
    other_view = await client.get(
        f"{API}/chat/sessions/{created.json()['id']}/messages", headers=other_headers
    )
    assert other_view.status_code == 404
