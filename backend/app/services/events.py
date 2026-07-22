"""Realtime pipeline status: Redis pub/sub publisher + WebSocket broadcaster."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Protocol

import redis.asyncio as aioredis

from app.core.logging import get_logger
from app.utils.enums import PIPELINE_PROGRESS, MeetingStatus

logger = get_logger(__name__)


def _channel(meeting_id: str) -> str:
    return f"meeting:{meeting_id}:events"


def _last_key(meeting_id: str) -> str:
    return f"meeting:{meeting_id}:status"


def build_event(meeting_id: str, status: MeetingStatus, message: str | None = None) -> dict:
    return {
        "meeting_id": str(meeting_id),
        "stage": status.value,
        "status": status.value,
        "progress": PIPELINE_PROGRESS.get(status, 0),
        "message": message,
        "timestamp": datetime.now(UTC).isoformat(),
    }


class StatusPublisher(Protocol):
    async def publish(
        self, meeting_id: str, status: MeetingStatus, message: str | None = None
    ) -> None: ...


class RedisStatusPublisher:
    def __init__(self, redis_client: aioredis.Redis):
        self._redis = redis_client

    async def publish(
        self, meeting_id: str, status: MeetingStatus, message: str | None = None
    ) -> None:
        event = build_event(meeting_id, status, message)
        payload = json.dumps(event)
        try:
            await self._redis.set(_last_key(meeting_id), payload, ex=3600)
            await self._redis.publish(_channel(meeting_id), payload)
        except Exception as exc:  # realtime is best-effort; never break the pipeline
            logger.warning("status_publish_failed", error=str(exc), meeting_id=meeting_id)


class RedisEventBroadcaster:
    """Server side of the WebSocket: replays last status then streams events."""

    def __init__(self, redis_client: aioredis.Redis):
        self._redis = redis_client

    async def last(self, meeting_id: str) -> dict | None:
        try:
            raw = await self._redis.get(_last_key(meeting_id))
            return json.loads(raw) if raw else None
        except Exception:
            return None

    async def subscribe(self, meeting_id: str) -> AsyncIterator[dict]:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(_channel(meeting_id))
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    yield json.loads(message["data"])
                except (TypeError, json.JSONDecodeError):
                    continue
        finally:
            await pubsub.unsubscribe(_channel(meeting_id))
            await pubsub.close()
