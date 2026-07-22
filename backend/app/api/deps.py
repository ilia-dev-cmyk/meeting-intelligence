"""Shared FastAPI dependencies: auth, RBAC, services."""

import uuid
from collections.abc import Callable
from functools import lru_cache

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.db import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.redis_client import get_redis
from app.core.security import decode_access_token
from app.models.user import User
from app.repositories.user import UserRepository
from app.services.embeddings import EmbeddingProvider, build_embedding_provider
from app.services.events import RedisEventBroadcaster
from app.services.llm import LLMClient, build_llm_client
from app.services.storage import ObjectStorage, build_storage
from app.utils.enums import Role

bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    if credentials is None:
        raise UnauthorizedError("Missing bearer token")
    payload = decode_access_token(credentials.credentials, settings)
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Malformed token subject") from exc
    user = await UserRepository(db).get(user_id)
    if user is None:
        raise UnauthorizedError("User no longer exists")
    if not user.is_active:
        raise ForbiddenError("Account is deactivated")
    return user


def require_roles(*roles: Role) -> Callable:
    async def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise ForbiddenError("Admin privileges required")
        return user

    return checker


get_admin = require_roles(Role.admin)


@lru_cache
def get_storage() -> ObjectStorage:
    return build_storage(get_settings())


@lru_cache
def get_embeddings() -> EmbeddingProvider:
    return build_embedding_provider(get_settings())


@lru_cache
def get_llm() -> LLMClient:
    return build_llm_client(get_settings())


@lru_cache
def get_broadcaster() -> RedisEventBroadcaster:
    return RedisEventBroadcaster(get_redis())
