"""Auth use-cases: register, login, refresh rotation, logout."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.models.user import User
from app.repositories.audit_log import AuditLogRepository
from app.repositories.token import TokenRepository
from app.repositories.user import UserRepository
from app.schemas.auth import TokenPair
from app.utils.enums import Role


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.tokens = TokenRepository(db)
        self.logs = AuditLogRepository(db)

    async def register(self, email: str, password: str, full_name: str, ip=None) -> User:
        if await self.users.get_by_email(email):
            raise ConflictError("Email is already registered")
        user = User(
            email=email.lower(),
            full_name=full_name,
            hashed_password=hash_password(password),
            role=Role.user,
        )
        self.users.add(user)
        await self.logs.record(
            "auth.register", actor_email=email, target_type="user", ip=ip
        )
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def login(self, email: str, password: str, ip=None) -> TokenPair:
        user = await self.users.get_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            await self.logs.record("auth.login_failed", actor_email=email, ip=ip)
            await self.db.commit()
            raise UnauthorizedError("Invalid email or password")
        if not user.is_active:
            raise ForbiddenError("Account is deactivated")
        await self.logs.record(
            "auth.login", actor_id=user.id, actor_email=user.email, ip=ip
        )
        pair = await self._issue_pair(user)
        await self.db.commit()
        return pair

    async def refresh(self, refresh_token: str) -> TokenPair:
        stored = await self.tokens.get_by_hash(hash_refresh_token(refresh_token))
        if stored is None or not TokenRepository.is_valid(stored):
            raise UnauthorizedError("Invalid or expired refresh token")
        user = await self.users.get(stored.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Account unavailable")
        await self.tokens.revoke(stored)  # rotation: one-time use
        pair = await self._issue_pair(user)
        await self.db.commit()
        return pair

    async def logout(self, user_id: uuid.UUID, refresh_token: str) -> None:
        stored = await self.tokens.get_by_hash(hash_refresh_token(refresh_token))
        if stored and stored.user_id == user_id:
            await self.tokens.revoke(stored)
        await self.db.commit()

    async def change_password(
        self, user: User, current_password: str, new_password: str
    ) -> None:
        if not verify_password(current_password, user.hashed_password):
            raise UnauthorizedError("Current password is incorrect")
        user.hashed_password = hash_password(new_password)
        await self.tokens.revoke_all_for_user(user.id)
        await self.db.commit()

    async def _issue_pair(self, user: User) -> TokenPair:
        refresh = generate_refresh_token()
        await self.tokens.issue(
            user.id, hash_refresh_token(refresh), self.settings.refresh_token_expire_days
        )
        access = create_access_token(user.id, user.role.value, self.settings)
        return TokenPair(
            access_token=access,
            refresh_token=refresh,
            expires_in=self.settings.access_token_expire_minutes * 60,
        )
