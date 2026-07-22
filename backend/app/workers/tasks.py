"""Celery tasks. Sync wrappers spin an event loop and run the async pipeline."""

import asyncio
import uuid

import redis.asyncio as aioredis
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.core.celery_app import celery_app
from app.core.db import build_engine, build_session_factory
from app.core.logging import get_logger
from app.services.analyzer import MeetingAnalysisService
from app.services.embeddings import build_embedding_provider
from app.services.events import RedisStatusPublisher
from app.services.llm import build_llm_client
from app.services.pipeline import MeetingPipeline
from app.services.storage import build_storage
from app.services.transcription import build_transcription_service

logger = get_logger(__name__)


def enqueue_processing(meeting_id: uuid.UUID) -> None:
    """Called by the API layer (patched out in tests)."""
    process_meeting_task.delay(str(meeting_id))


@celery_app.task(name="process_meeting", bind=True, max_retries=0)
def process_meeting_task(self, meeting_id: str) -> None:  # pragma: no cover
    asyncio.run(_run_pipeline(uuid.UUID(meeting_id)))


async def _run_pipeline(meeting_id: uuid.UUID) -> None:  # pragma: no cover
    settings = get_settings()
    engine = build_engine(settings, poolclass=NullPool)
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    try:
        pipeline = MeetingPipeline(
            settings=settings,
            session_factory=build_session_factory(engine),
            storage=build_storage(settings),
            transcriber=build_transcription_service(settings),
            analyzer=MeetingAnalysisService(build_llm_client(settings)),
            embeddings=build_embedding_provider(settings),
            publisher=RedisStatusPublisher(redis_client),
        )
        await pipeline.run(meeting_id)
    finally:
        await engine.dispose()
        await redis_client.aclose()
