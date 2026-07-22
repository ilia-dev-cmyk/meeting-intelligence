import uuid
from typing import Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base

T = TypeVar("T", bound=Base)


class BaseRepository(Generic[T]):
    model: type[T]

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, obj_id: uuid.UUID | str) -> T | None:
        return await self.session.get(self.model, obj_id)

    def add(self, obj: T) -> T:
        self.session.add(obj)
        return obj

    async def delete(self, obj: T) -> None:
        await self.session.delete(obj)

    async def flush(self) -> None:
        await self.session.flush()

    async def commit(self) -> None:
        await self.session.commit()

    async def _first(self, stmt) -> T | None:
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def _many(self, stmt) -> list[T]:
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    def _page(self, stmt, skip: int, limit: int):
        return stmt.offset(skip).limit(limit)

    def _by_id(self, obj_id: uuid.UUID | str):
        return select(self.model).where(self.model.id == obj_id)
