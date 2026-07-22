import io

from app.config import get_settings
from app.models.meeting import Meeting
from app.repositories.chunk import ChunkRepository
from app.services.analyzer import MeetingAnalysisService
from app.services.embeddings import HashEmbeddingProvider
from app.services.llm import (
    OpenAILLMClient,
    StubLLMClient,
    build_llm_client,
)
from app.services.pipeline import MeetingPipeline
from app.services.transcription import (
    StubTranscriptionService,
    build_transcription_service,
)
from app.utils.enums import MeetingStatus
from tests.conftest import seed_file_and_meeting


async def _reload(session_factory, meeting_id):
    """Read the meeting through a fresh session (pipeline commits on its own)."""
    async with session_factory() as fresh:
        return await fresh.get(Meeting, meeting_id)


def _pipeline(session_factory, storage, broadcaster, transcriber=None, llm=None):
    settings = get_settings()
    return MeetingPipeline(
        settings=settings,
        session_factory=session_factory,
        storage=storage,
        transcriber=transcriber or StubTranscriptionService(),
        analyzer=MeetingAnalysisService(llm or StubLLMClient()),
        embeddings=HashEmbeddingProvider(dimensions=settings.embedding_dimensions),
        publisher=broadcaster,
    )


async def test_pipeline_end_to_end_success(db, session_factory, fake_storage, broadcaster):
    headers_user = await _mk_user(db)
    media, meeting = await seed_file_and_meeting(db, headers_user, status="queued")
    media.storage_key = "audio/x.wav"
    media.extension = "wav"
    await db.commit()
    fake_storage.objects["audio/x.wav"] = b"fake-audio-bytes"

    await _pipeline(session_factory, fake_storage, broadcaster).run(meeting.id)

    result = await _reload(session_factory, meeting.id)
    assert result.status == MeetingStatus.finished
    assert result.transcript and "Ali promised" in result.transcript
    assert result.summary
    assert result.word_count > 10
    assert result.duration_seconds and result.duration_seconds > 0
    assert result.processing_seconds is not None
    assert result.cost_usd > 0
    assert result.sentiment["label"] in {"positive", "neutral", "negative", "mixed"}

    # action items / topics extracted by the (stub) analyzer
    assert any("pending" in (a.get("status") or "") or a for a in result.action_items)
    assert result.topics

    # chunks embedded
    async with session_factory() as fresh:
        assert await ChunkRepository(fresh).count_for_meeting(meeting.id) >= 1

    # realtime events in expected order
    stages = [e["stage"] for e in broadcaster.events[str(meeting.id)]]
    assert stages == ["transcribing", "summarizing", "embedding", "finished"]
    assert broadcaster.events[str(meeting.id)][-1]["progress"] == 100


async def test_pipeline_pdf_path(db, session_factory, fake_storage, broadcaster):
    from pypdf import PdfWriter

    user = await _mk_user(db)
    media, meeting = await seed_file_and_meeting(db, user, status="queued")
    media.storage_key = "docs/report.pdf"
    media.extension = "pdf"
    await db.commit()

    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buffer)
    fake_storage.objects["docs/report.pdf"] = buffer.getvalue()

    await _pipeline(session_factory, fake_storage, broadcaster).run(meeting.id)

    result = await _reload(session_factory, meeting.id)
    assert result.status == MeetingStatus.finished
    assert result.language == "doc"


async def test_pipeline_marks_failed_on_storage_error(db, session_factory, fake_storage, broadcaster):
    user = await _mk_user(db)
    media, meeting = await seed_file_and_meeting(db, user, status="queued")
    media.storage_key = "missing/file.wav"
    media.extension = "wav"
    await db.commit()

    await _pipeline(session_factory, fake_storage, broadcaster).run(meeting.id)

    result = await _reload(session_factory, meeting.id)
    assert result.status == MeetingStatus.failed
    assert result.error
    stages = [e["stage"] for e in broadcaster.events[str(meeting.id)]]
    assert stages[0] == "transcribing"
    assert stages[-1] == "failed"


async def test_pipeline_fails_on_empty_transcript(db, session_factory, fake_storage, broadcaster):
    from app.services.transcription import TranscriptResult

    class EmptyTranscriber(StubTranscriptionService):
        async def transcribe(self, file_path):
            return TranscriptResult(text="", segments=[], language="en", duration_seconds=1.0)

    user = await _mk_user(db)
    media, meeting = await seed_file_and_meeting(db, user, status="queued")
    media.storage_key = "audio/empty.wav"
    media.extension = "wav"
    await db.commit()
    fake_storage.objects["audio/empty.wav"] = b"silence"

    await _pipeline(
        session_factory, fake_storage, broadcaster, transcriber=EmptyTranscriber()
    ).run(meeting.id)

    result = await _reload(session_factory, meeting.id)
    assert result.status == MeetingStatus.failed
    assert "empty" in result.error.lower()


async def test_pipeline_missing_meeting_is_noop(session_factory, fake_storage, broadcaster):
    import uuid

    pipeline = _pipeline(session_factory, fake_storage, broadcaster)
    await pipeline.run(uuid.uuid4())  # should not raise
    assert broadcaster.events == {}


# --------------------------------------------------------------------- misc


async def _mk_user(db):

    email = f"pipe-{id(db)}@example.com"
    from app.core.security import hash_password
    from app.models.user import User
    from app.utils.enums import Role

    user = User(email=email, full_name="Pipeline", hashed_password=hash_password("password123"), role=Role.user)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


def test_provider_factories(settings_override=None):
    from app.config import Settings

    s = Settings(openai_api_key=None, llm_provider="auto", whisper_provider="auto", embedding_provider="auto")
    assert isinstance(build_llm_client(s), StubLLMClient)
    assert isinstance(build_transcription_service(s), StubTranscriptionService)

    s2 = Settings(openai_api_key="sk-test", llm_provider="auto", whisper_provider="auto", embedding_provider="auto")
    assert isinstance(build_llm_client(s2), OpenAILLMClient)


def test_stub_llm_chat_and_analysis():
    import asyncio
    import json

    llm = StubLLMClient()
    analysis_raw = asyncio.run(
        llm.complete("sys", "Transcript: Ali will send the report by Friday. All good.", json_mode=True)
    )
    data = json.loads(analysis_raw.text)
    assert data["action_items"][0]["assignee"] == "Ali"

    chat = asyncio.run(llm.complete("sys", "Context:\n[1] deadlines are friday\n\nQuestion: deadlines?", json_mode=False))
    assert "friday" in chat.text.lower()


async def test_openai_llm_requires_call(monkeypatch):
    class FakeCompletions:
        async def create(self, **kwargs):
            from types import SimpleNamespace

            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="hello"))],
                usage=SimpleNamespace(prompt_tokens=3, completion_tokens=4),
            )

    from app.config import Settings

    client = OpenAILLMClient(Settings(openai_api_key="sk-x"))
    monkeypatch.setattr(client._client.chat, "completions", FakeCompletions())
    response = await client.complete("s", "u", json_mode=True)
    assert response.text == "hello"
    assert response.prompt_tokens == 3
