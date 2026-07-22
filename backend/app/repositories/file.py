import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models.file import MediaFile
from app.models.meeting import Meeting
from app.models.user import User
from app.repositories.base import BaseRepository


class FileRepository(BaseRepository[MediaFile]):
    model = MediaFile

    def _visible(self, user: User):
        stmt = select(MediaFile)
        if user.role.value != "admin":
            stmt = stmt.where(MediaFile.owner_id == user.id)
        return stmt

    async def list_for_user(
        self, user: User, skip: int = 0, limit: int = 20
    ) -> tuple[list[MediaFile], int]:
        base = self._visible(user)
        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = await self._many(
            self._page(base.order_by(MediaFile.created_at.desc()), skip, limit)
        )
        return items, total

    async def get_for_user(self, file_id: uuid.UUID | str, user: User) -> MediaFile | None:
        return await self._first(self._visible(user).where(MediaFile.id == file_id))

    async def list_all_with_owner(
        self, skip: int = 0, limit: int = 20
    ) -> tuple[list[tuple[MediaFile, str, str | None]], int]:
        from app.models.user import User as UserModel

        base = (
            select(MediaFile, UserModel.email, Meeting.status)
            .join(UserModel, MediaFile.owner_id == UserModel.id)
            .outerjoin(Meeting, Meeting.file_id == MediaFile.id)
        )
        total = (
            await self.session.execute(select(func.count()).select_from(MediaFile))
        ).scalar_one()
        result = await self.session.execute(
            self._page(base.order_by(MediaFile.created_at.desc()), skip, limit)
        )
        return list(result.all()), total

    async def get_with_meeting(self, file_id) -> MediaFile | None:
        return await self._first(
            select(MediaFile)
            .options(selectinload(MediaFile.meeting))
            .where(MediaFile.id == file_id)
        )
