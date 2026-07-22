import uuid

from sqlalchemy import func, select

from app.models.chat import ChatMessage, ChatSession
from app.repositories.base import BaseRepository


class ChatRepository(BaseRepository[ChatSession]):
    model = ChatSession

    async def create_session(
        self, user_id: uuid.UUID, title: str, meeting_id: uuid.UUID | None = None
    ) -> ChatSession:
        session = ChatSession(user_id=user_id, title=title, meeting_id=meeting_id)
        self.add(session)
        await self.session.flush()
        return session

    async def get_session(self, session_id, user_id: uuid.UUID) -> ChatSession | None:
        return await self._first(
            select(ChatSession).where(
                ChatSession.id == session_id, ChatSession.user_id == user_id
            )
        )

    async def list_sessions(
        self, user_id: uuid.UUID, skip: int = 0, limit: int = 20
    ) -> tuple[list[ChatSession], int]:
        base = select(ChatSession).where(ChatSession.user_id == user_id)
        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = await self._many(
            self._page(base.order_by(ChatSession.created_at.desc()), skip, limit)
        )
        return items, total

    async def add_message(
        self,
        session_id: uuid.UUID,
        role: str,
        content: str,
        sources: list | None = None,
    ) -> ChatMessage:
        message = ChatMessage(
            session_id=session_id, role=role, content=content, sources=sources
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def list_messages(
        self, session_id: uuid.UUID, skip: int = 0, limit: int = 100
    ) -> tuple[list[ChatMessage], int]:
        base = select(ChatMessage).where(ChatMessage.session_id == session_id)
        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        result = await self.session.execute(
            self._page(base.order_by(ChatMessage.created_at.asc()), skip, limit)
        )
        return list(result.scalars().all()), total
