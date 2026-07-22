import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models.meeting import Meeting
from app.models.user import User
from app.repositories.base import BaseRepository
from app.utils.enums import MeetingStatus


class MeetingRepository(BaseRepository[Meeting]):
    model = Meeting

    def _visible(self, user: User):
        stmt = select(Meeting)
        if user.role.value != "admin":
            stmt = stmt.where(Meeting.owner_id == user.id)
        return stmt

    async def list_for_user(
        self, user: User, status: MeetingStatus | None = None, skip: int = 0, limit: int = 20
    ) -> tuple[list[Meeting], int]:
        base = self._visible(user)
        if status:
            base = base.where(Meeting.status == status)
        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = await self._many(
            self._page(base.order_by(Meeting.created_at.desc()), skip, limit)
        )
        return items, total

    async def get_for_user(self, meeting_id, user: User) -> Meeting | None:
        return await self._first(
            self._visible(user)
            .options(selectinload(Meeting.file))
            .where(Meeting.id == meeting_id)
        )

    async def get_with_file(self, meeting_id) -> Meeting | None:
        return await self._first(
            select(Meeting)
            .options(selectinload(Meeting.file))
            .where(Meeting.id == meeting_id)
        )

    # ---- dashboard aggregations ----

    def _scoped(self, stmt, owner_id: uuid.UUID | None):
        return stmt.where(Meeting.owner_id == owner_id) if owner_id else stmt

    async def overview(self, owner_id: uuid.UUID | None):
        from app.models.file import MediaFile

        meetings = await self.session.execute(
            self._scoped(
                select(
                    func.count().label("total"),
                    func.count().filter(Meeting.status == MeetingStatus.finished).label(
                        "finished"
                    ),
                    func.count().filter(Meeting.status == MeetingStatus.failed).label("failed"),
                    func.count()
                    .filter(
                        Meeting.status.in_(
                            [
                                MeetingStatus.queued,
                                MeetingStatus.uploaded,
                                MeetingStatus.transcribing,
                                MeetingStatus.summarizing,
                                MeetingStatus.embedding,
                            ]
                        )
                    )
                    .label("in_progress"),
                    func.coalesce(func.sum(Meeting.processing_seconds), 0.0).label("proc_sum"),
                    func.coalesce(func.sum(Meeting.cost_usd), 0.0).label("cost_sum"),
                ),
                owner_id,
            )
        )
        row = meetings.one()

        files_stmt = select(
            func.count().label("files"), func.coalesce(func.sum(MediaFile.size_bytes), 0).label("bytes")
        ).select_from(MediaFile)
        if owner_id:
            files_stmt = files_stmt.where(MediaFile.owner_id == owner_id)
        files_row = (await self.session.execute(files_stmt)).one()
        return row, files_row

    async def timeseries(self, owner_id: uuid.UUID | None, days: int):
        since = datetime.now(UTC) - timedelta(days=days)
        day = func.date_trunc("day", Meeting.created_at).label("day")
        stmt = (
            select(
                day,
                func.count().label("files"),
                func.coalesce(func.sum(Meeting.processing_seconds), 0.0).label("proc"),
                func.coalesce(func.sum(Meeting.cost_usd), 0.0).label("cost"),
            )
            .where(Meeting.created_at >= since)
            .group_by(day)
            .order_by(day)
        )
        stmt = self._scoped(stmt, owner_id)
        result = await self.session.execute(stmt)
        return list(result.all())
