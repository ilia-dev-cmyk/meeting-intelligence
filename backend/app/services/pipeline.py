"""The AI pipeline: transcription -> analysis -> embeddings, with live status."""

import tempfile
import uuid
from datetime import UTC, datetime
from time import perf_counter

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.core.logging import get_logger
from app.core.metrics import PIPELINE_EVENTS, PIPELINE_STAGE_DURATION
from app.models.chunk import TranscriptChunk
from app.models.meeting import Meeting
from app.repositories.chunk import ChunkRepository
from app.repositories.meeting import MeetingRepository
from app.services.analyzer import MeetingAnalysisService
from app.services.cost import estimate_cost_usd
from app.services.embeddings import EmbeddingProvider
from app.services.events import StatusPublisher
from app.services.storage import ObjectStorage
from app.services.transcription import (
    TranscriptionService,
    extract_text_from_pdf,
    is_pdf,
)
from app.utils.enums import MeetingStatus
from app.utils.text import chunk_text, estimate_tokens, word_count

logger = get_logger(__name__)


class MeetingPipeline:
    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker,
        storage: ObjectStorage,
        transcriber: TranscriptionService,
        analyzer: MeetingAnalysisService,
        embeddings: EmbeddingProvider,
        publisher: StatusPublisher,
    ):
        self._settings = settings
        self._session_factory = session_factory
        self._storage = storage
        self._transcriber = transcriber
        self._analyzer = analyzer
        self._embeddings = embeddings
        self._publisher = publisher

    async def run(self, meeting_id: uuid.UUID) -> None:
        started = datetime.now(UTC)
        async with self._session_factory() as db:
            meeting = await MeetingRepository(db).get_with_file(meeting_id)
            if meeting is None:
                logger.error("pipeline_meeting_not_found", meeting_id=str(meeting_id))
                return
            storage_key = meeting.file.storage_key
            extension = meeting.file.extension

        try:
            # ---- Stage 1: transcription -------------------------------------
            await self._set_status(meeting_id, MeetingStatus.transcribing)
            text, duration, language = await self._stage(
                "transcribing",
                lambda: self._transcribe(storage_key, extension, meeting_id),
            )
            await self._update(
                meeting_id,
                transcript=text,
                duration_seconds=duration,
                language=language,
                word_count=word_count(text),
                processing_started_at=started,
            )

            # ---- Stage 2: summarization / action items / topics / sentiment --
            await self._set_status(meeting_id, MeetingStatus.summarizing)
            analysis = await self._stage(
                "summarizing", lambda: self._analyzer.analyze(text)
            )
            await self._update(
                meeting_id,
                summary=analysis.summary,
                action_items=[item.model_dump() for item in analysis.action_items],
                topics=analysis.topics,
                sentiment=analysis.sentiment.model_dump(),
            )

            # ---- Stage 3: chunk + embed + index ------------------------------
            await self._set_status(meeting_id, MeetingStatus.embedding)
            chunks_created = await self._stage(
                "embedding", lambda: self._embed(meeting_id, text)
            )

            # ---- Done ---------------------------------------------------------
            finished = datetime.now(UTC)
            await self._update(
                meeting_id,
                status=MeetingStatus.finished,
                processing_finished_at=finished,
                processing_seconds=round((finished - started).total_seconds(), 3),
                cost_usd=estimate_cost_usd(duration, len(text)),
                error=None,
            )
            await self._set_status(meeting_id, MeetingStatus.finished)
            PIPELINE_EVENTS.labels(stage="pipeline", outcome="finished").inc()
            logger.info(
                "pipeline_finished", meeting_id=str(meeting_id), chunks=chunks_created
            )
        except Exception as exc:  # noqa: BLE001 - pipeline must record, not crash
            logger.exception("pipeline_failed", meeting_id=str(meeting_id), error=str(exc))
            await self._update(
                meeting_id,
                status=MeetingStatus.failed,
                error=str(exc)[:1000],
                processing_finished_at=datetime.now(UTC),
            )
            await self._set_status(meeting_id, MeetingStatus.failed, message=str(exc)[:300])
            PIPELINE_EVENTS.labels(stage="pipeline", outcome="failed").inc()

    # ------------------------------------------------------------------ stages

    async def _transcribe(
        self, storage_key: str, extension: str, meeting_id: uuid.UUID
    ) -> tuple[str, float | None, str]:
        data = await self._storage.download(storage_key)
        with tempfile.NamedTemporaryFile(suffix=f".{extension}", delete=True) as tmp:
            tmp.write(data)
            tmp.flush()
            if is_pdf(tmp.name):
                text = extract_text_from_pdf(tmp.name)
                return text, None, "doc"
            result = await self._transcriber.transcribe(tmp.name)
            if not result.text.strip():
                raise ValueError("Transcription produced empty text")
            return result.text, result.duration_seconds, result.language

    async def _embed(self, meeting_id: uuid.UUID, text: str) -> int:
        pieces = chunk_text(
            text,
            max_chars=self._settings.chunk_max_chars,
            overlap=self._settings.chunk_overlap_chars,
        )
        vectors: list[list[float]] = []
        batch = self._settings.embedding_batch_size
        for i in range(0, len(pieces), batch):
            vectors.extend(await self._embeddings.embed(pieces[i : i + batch]))
        async with self._session_factory() as db:
            repo = ChunkRepository(db)
            await repo.delete_for_meeting(meeting_id)
            meeting = await db.get(Meeting, meeting_id)
            rows = [
                TranscriptChunk(
                    meeting_id=meeting_id,
                    owner_id=meeting.owner_id,
                    chunk_index=idx,
                    text=piece,
                    token_count=estimate_tokens(piece),
                    embedding=vector,
                )
                for idx, (piece, vector) in enumerate(zip(pieces, vectors, strict=True))
            ]
            await repo.bulk_create(rows)
            await db.commit()
            return len(rows)

    # ------------------------------------------------------------------ helpers

    async def _update(self, meeting_id: uuid.UUID, **fields) -> None:
        async with self._session_factory() as db:
            meeting = await db.get(Meeting, meeting_id)
            if meeting is None:
                return
            for key, value in fields.items():
                setattr(meeting, key, value)
            await db.commit()

    async def _set_status(
        self, meeting_id: uuid.UUID, status: MeetingStatus, message: str | None = None
    ) -> None:
        await self._update(meeting_id, status=status)
        await self._publisher.publish(str(meeting_id), status, message)

    async def _stage(self, stage: str, fn):
        timer = perf_counter()
        result = await fn()
        PIPELINE_STAGE_DURATION.labels(stage=stage).observe(perf_counter() - timer)
        PIPELINE_EVENTS.labels(stage=stage, outcome="ok").inc()
        return result
