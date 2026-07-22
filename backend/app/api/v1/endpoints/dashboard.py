from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.user import User
from app.repositories.meeting import MeetingRepository
from app.repositories.user import UserRepository
from app.schemas.dashboard import OverviewOut, TimeseriesOut, TimeseriesPoint
from app.utils.enums import Role

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=OverviewOut)
async def overview(
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> OverviewOut:
    admin = user.role == Role.admin
    owner_scope = None if admin else user.id
    meetings_row, files_row = await MeetingRepository(db).overview(owner_scope)
    total_users = await UserRepository(db).count() if admin else None
    avg = (
        float(meetings_row.proc_sum) / meetings_row.finished if meetings_row.finished else 0.0
    )
    return OverviewOut(
        total_files=files_row.files,
        total_meetings=meetings_row.total,
        finished=meetings_row.finished,
        failed=meetings_row.failed,
        in_progress=meetings_row.in_progress,
        total_processing_seconds=float(meetings_row.proc_sum),
        avg_processing_seconds=round(avg, 3),
        total_cost_usd=round(float(meetings_row.cost_sum), 6),
        storage_bytes=int(files_row.bytes),
        total_users=total_users,
    )


@router.get("/timeseries", response_model=TimeseriesOut)
async def timeseries(
    days: int = Query(30, ge=1, le=365),
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> TimeseriesOut:
    owner_scope = None if user.role == Role.admin else user.id
    rows = await MeetingRepository(db).timeseries(owner_scope, days)
    points = [
        TimeseriesPoint(
            date=row.day.date().isoformat() if row.day else "",
            files=row.files,
            processing_seconds=float(row.proc),
            cost_usd=round(float(row.cost), 6),
        )
        for row in rows
    ]
    return TimeseriesOut(days=days, points=points)
