import uuid

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import get_current_user
from app.core.db import get_db
from app.core.exceptions import NotFoundError
from app.models.meeting import Meeting
from app.models.user import User
from app.repositories.audit_log import AuditLogRepository
from app.repositories.chunk import ChunkRepository
from app.repositories.meeting import MeetingRepository
from app.schemas.auth import ActionItem, SentimentResult
from app.schemas.common import Page, PageParams, pagination_params
from app.schemas.meeting import (
    MeetingDetail,
    MeetingListItem,
    MeetingStatusOut,
    TranscriptOut,
)
from app.utils.enums import PIPELINE_PROGRESS, MeetingStatus
from app.workers.tasks import enqueue_processing

router = APIRouter(prefix="/meetings", tags=["meetings"])


def _list_item(meeting: Meeting) -> MeetingListItem:
    return MeetingListItem(
        id=str(meeting.id),
        title=meeting.title,
        status=meeting.status.value,
        language=meeting.language,
        duration_seconds=meeting.duration_seconds,
        cost_usd=meeting.cost_usd,
        created_at=meeting.created_at.isoformat(),
    )


async def _get_or_404(db, meeting_id: uuid.UUID, user: User) -> Meeting:
    meeting = await MeetingRepository(db).get_for_user(meeting_id, user)
    if meeting is None:
        raise NotFoundError("Meeting not found")
    return meeting


@router.get("", response_model=Page[MeetingListItem])
async def list_meetings(
    status: MeetingStatus | None = Query(None),
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[MeetingListItem]:
    items, total = await MeetingRepository(db).list_for_user(
        user, status, page.skip, page.limit
    )
    return Page(
        items=[_list_item(m) for m in items], total=total, skip=page.skip, limit=page.limit
    )


@router.get("/{meeting_id}", response_model=MeetingDetail)
async def get_meeting(
    meeting_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> MeetingDetail:
    meeting = await _get_or_404(db, meeting_id, user)
    chunks_count = await ChunkRepository(db).count_for_meeting(meeting.id)
    return MeetingDetail(
        **_list_item(meeting).model_dump(),
        summary=meeting.summary,
        action_items=[ActionItem.model_validate(a) for a in (meeting.action_items or [])],
        topics=meeting.topics or [],
        sentiment=SentimentResult.model_validate(meeting.sentiment or {}),
        word_count=meeting.word_count,
        processing_seconds=meeting.processing_seconds,
        error=meeting.error,
        original_filename=meeting.file.original_filename if meeting.file else None,
        chunks_count=chunks_count,
    )


@router.get("/{meeting_id}/transcript", response_model=TranscriptOut)
async def get_transcript(
    meeting_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> TranscriptOut:
    meeting = await _get_or_404(db, meeting_id, user)
    return TranscriptOut(meeting_id=str(meeting.id), transcript=meeting.transcript or "")


@router.get("/{meeting_id}/status", response_model=MeetingStatusOut)
async def get_status(
    meeting_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> MeetingStatusOut:
    meeting = await _get_or_404(db, meeting_id, user)
    return MeetingStatusOut(
        meeting_id=str(meeting.id),
        status=meeting.status.value,
        progress=PIPELINE_PROGRESS.get(meeting.status, 0),
        error=meeting.error,
    )


@router.post("/{meeting_id}/reprocess", response_model=MeetingStatusOut, status_code=202)
async def reprocess(
    meeting_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> MeetingStatusOut:
    meeting = await _get_or_404(db, meeting_id, user)
    meeting.status = MeetingStatus.queued
    meeting.error = None
    await AuditLogRepository(db).record(
        "meeting.reprocess",
        actor_id=user.id,
        actor_email=user.email,
        target_type="meeting",
        target_id=str(meeting.id),
        ip=request.client.host if request.client else None,
    )
    await db.commit()
    enqueue_processing(meeting.id)
    return MeetingStatusOut(
        meeting_id=str(meeting.id),
        status=meeting.status.value,
        progress=PIPELINE_PROGRESS[MeetingStatus.queued],
    )
