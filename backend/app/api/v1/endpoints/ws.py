"""WebSocket: live pipeline status for a meeting.

Connect:  ws://host/api/v1/ws/meetings/{meeting_id}?token=<access_token>
Replays the last known status, then streams stage events:
Uploading -> Transcribing -> Summarizing -> Embedding -> Finished | Failed
"""

import uuid

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from jose import JWTError  # noqa: F401  (kept for clarity of handled errors)

from app.api.deps import get_broadcaster
from app.config import Settings, get_settings
from app.core.db import get_db
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.security import decode_access_token
from app.repositories.meeting import MeetingRepository
from app.repositories.user import UserRepository
from app.services.events import RedisEventBroadcaster

logger = get_logger(__name__)

router = APIRouter(tags=["realtime"])


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
    await websocket.accept()
    await websocket.close(code=code, reason=reason)


@router.websocket("/ws/meetings/{meeting_id}")
async def meeting_events_ws(
    websocket: WebSocket,
    meeting_id: uuid.UUID,
    token: str = Query(...),
    db=Depends(get_db),
    broadcaster: RedisEventBroadcaster = Depends(get_broadcaster),
    settings: Settings = Depends(get_settings),
):
    # --- authenticate (accept-then-close keeps behavior consistent across clients) ---
    try:
        payload = decode_access_token(token, settings)
        user = await UserRepository(db).get(uuid.UUID(payload["sub"]))
    except (AppError, KeyError, ValueError):
        user = None
    if user is None:
        await _close(websocket, 4401, "Unauthorized")
        return

    meeting = await MeetingRepository(db).get_for_user(meeting_id, user)
    if meeting is None:
        await _close(websocket, 4403, "Meeting not found or access denied")
        return

    await websocket.accept()
    last = await broadcaster.last(str(meeting_id))
    if last:
        await websocket.send_json(last)
    elif meeting.status:
        from app.utils.enums import PIPELINE_PROGRESS

        await websocket.send_json(
            {
                "meeting_id": str(meeting.id),
                "stage": meeting.status.value,
                "status": meeting.status.value,
                "progress": PIPELINE_PROGRESS.get(meeting.status, 0),
            }
        )

    logger.info("ws_client_connected", meeting_id=str(meeting_id))
    try:
        async for event in broadcaster.subscribe(str(meeting_id)):
            await websocket.send_json(event)
    except WebSocketDisconnect:
        logger.info("ws_client_disconnected", meeting_id=str(meeting_id))
