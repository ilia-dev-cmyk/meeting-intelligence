import uuid

from sqlalchemy import func, select

from app.models.audit_log import AuditLog
from app.repositories.base import BaseRepository


class AuditLogRepository(BaseRepository[AuditLog]):
    model = AuditLog

    async def record(
        self,
        action: str,
        actor_id: uuid.UUID | None = None,
        actor_email: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        meta: dict | None = None,
        ip: str | None = None,
    ) -> AuditLog:
        log = AuditLog(
            action=action,
            actor_id=actor_id,
            actor_email=actor_email,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            meta=meta or {},
            ip=ip,
        )
        self.add(log)
        await self.session.flush()
        return log

    async def list(
        self,
        action: str | None = None,
        actor_id: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[AuditLog], int]:
        stmt = select(AuditLog)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if actor_id:
            stmt = stmt.where(AuditLog.actor_id == actor_id)
        total = (
            await self.session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        items = await self._many(
            self._page(stmt.order_by(AuditLog.created_at.desc()), skip, limit)
        )
        return items, total
