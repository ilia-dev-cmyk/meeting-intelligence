from sqlalchemy import func, select

from app.models.user import User
from app.repositories.base import BaseRepository
from app.utils.enums import Role


class UserRepository(BaseRepository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        return await self._first(select(User).where(User.email == email.lower()))

    async def list(self, skip: int = 0, limit: int = 20) -> tuple[list[User], int]:
        total = (
            await self.session.execute(select(func.count()).select_from(User))
        ).scalar_one()
        items = await self._many(
            self._page(select(User).order_by(User.created_at.desc()), skip, limit)
        )
        return items, total

    async def count(self) -> int:
        return (await self.session.execute(select(func.count()).select_from(User))).scalar_one()

    async def set_role(self, user: User, role: Role) -> User:
        user.role = role
        await self.session.flush()
        return user

    async def set_active(self, user: User, active: bool) -> User:
        user.is_active = active
        await self.session.flush()
        return user
