"""Test bootstrap: env must be set BEFORE importing app modules."""

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://meetings:meetings@localhost:5432/meeting_test"
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("LLM_PROVIDER", "stub")
os.environ.setdefault("WHISPER_PROVIDER", "stub")
os.environ.setdefault("EMBEDDING_PROVIDER", "hash")

import uuid  # noqa: E402
from collections import defaultdict  # noqa: E402

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool  # noqa: E402

from app.api.deps import get_broadcaster, get_embeddings, get_llm, get_storage  # noqa: E402
from app.core.db import get_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.embeddings import HashEmbeddingProvider  # noqa: E402
from app.services.events import build_event  # noqa: E402
from app.services.llm import StubLLMClient  # noqa: E402
from app.utils.enums import Role  # noqa: E402

TEST_DB_URL = os.environ["DATABASE_URL"]


# ---------------------------------------------------------------------- fakes

class FakeStorage:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.ready = True

    async def upload(self, key, data, content_type):
        self.objects[key] = bytes(data) if isinstance(data, bytes | bytearray) else data.read()
        return key

    async def download(self, key):
        return self.objects[key]  # KeyError if missing -> used by failure tests

    async def presign(self, key, expires_seconds=3600):
        return f"fake://presigned/{key}?exp={expires_seconds}"

    async def delete(self, key):
        self.deleted.append(key)
        self.objects.pop(key, None)

    async def ensure_bucket(self):
        return None

    async def ping(self):
        if not self.ready:
            raise ConnectionError("storage down")
        return True


class InMemoryBroadcaster:
    """Acts as StatusPublisher (pipeline) and EventBroadcaster (websocket)."""

    def __init__(self):
        self.events: dict[str, list[dict]] = defaultdict(list)
        self.last_event=None

    async def publish(self, meeting_id, status, message=None):
        event = build_event(str(meeting_id), status, message)
        self.events[str(meeting_id)].append(event)
        self.last_event = event

    async def last(self, meeting_id):
        events = self.events.get(str(meeting_id), [])
        return events[-1] if events else None

    async def subscribe(self, meeting_id):
        for event in self.events.get(str(meeting_id), []):
            yield event


class FakeRedis:
    def __init__(self, healthy=True):
        self.healthy = healthy

    async def ping(self):
        if not self.healthy:
            raise ConnectionError("redis down")
        return True


# ------------------------------------------------------------------- fixtures


@pytest_asyncio.fixture()
async def engine():
    eng = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.execute(text("DROP TYPE IF EXISTS meeting_status"))
        await conn.execute(text("DROP TYPE IF EXISTS user_role"))
    await eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture()
async def db(session_factory):
    async with session_factory() as session:
        yield session


@pytest.fixture()
def fake_storage():
    return FakeStorage()


@pytest.fixture()
def broadcaster():
    return InMemoryBroadcaster()


@pytest.fixture()
def app(engine, session_factory, fake_storage, broadcaster, monkeypatch):
    from app.main import create_app

    application = create_app()

    async def _test_db():
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = _test_db
    application.dependency_overrides[get_storage] = lambda: fake_storage
    application.dependency_overrides[get_broadcaster] = lambda: broadcaster
    application.dependency_overrides[get_embeddings] = lambda: HashEmbeddingProvider()
    application.dependency_overrides[get_llm] = lambda: StubLLMClient()

    # prevent real Celery dispatch
    import app.api.v1.endpoints.files as files_module
    import app.api.v1.endpoints.meetings as meetings_module

    enqueued: list[str] = []
    fake_enqueue = lambda meeting_id: enqueued.append(str(meeting_id))  # noqa: E731
    monkeypatch.setattr(files_module, "enqueue_processing", fake_enqueue)
    monkeypatch.setattr(meetings_module, "enqueue_processing", fake_enqueue)
    application.state.enqueued = enqueued
    return application


@pytest_asyncio.fixture()
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


# ------------------------------------------------------------------- helpers


API = "/api/v1"


async def register_user(client, email="user@example.com", password="password123", name="Test User"):
    return await client.post(
        f"{API}/auth/register",
        json={"email": email, "password": password, "full_name": name},
    )


async def login_user(client, email="user@example.com", password="password123"):
    return await client.post(
        f"{API}/auth/login", json={"email": email, "password": password}
    )


async def auth_headers(client, email="user@example.com", password="password123", name="Test User"):
    await register_user(client, email, password, name)
    response = await login_user(client, email, password)
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, response.json()


async def create_admin(db, email="admin@example.com", password="adminpass123", name="Admin"):
    user = User(
        email=email,
        full_name=name,
        hashed_password=hash_password(password),
        role=Role.admin,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def seed_file_and_meeting(db, owner, status="finished", title="Demo meeting"):
    from app.models.file import MediaFile
    from app.models.meeting import Meeting

    media = MediaFile(
        owner_id=owner.id,
        original_filename=f"{title}.wav",
        extension="wav",
        content_type="audio/wav",
        size_bytes=2048,
        bucket="meetings",
        storage_key=f"{owner.id}/{uuid.uuid4()}.wav",
    )
    db.add(media)
    from app.utils.enums import MeetingStatus

    meeting = Meeting(
        owner_id=owner.id,
        file=media,
        title=title,
        status=MeetingStatus(status),
    )
    db.add(meeting)
    await db.commit()
    await db.refresh(meeting)
    return media, meeting


@pytest_asyncio.fixture()
async def user(client):
    headers, tokens = await auth_headers(client)
    return {"headers": headers, "tokens": tokens}
