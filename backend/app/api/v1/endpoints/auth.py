from fastapi import APIRouter, Depends, Request

from app.api.deps import get_current_user
from app.config import Settings, get_settings
from app.core.db import get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UpdateProfileRequest,
    UserOut,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.isoformat(),
    )


@router.post("/register", response_model=TokenPair, status_code=201)
async def register(
    body: RegisterRequest,
    request: Request,
    db=Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    service = AuthService(db, settings)
    await service.register(body.email, body.password, body.full_name, _client_ip(request))
    return await service.login(body.email, body.password, _client_ip(request))


@router.post("/login", response_model=TokenPair)
async def login(
    body: LoginRequest,
    request: Request,
    db=Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    service = AuthService(db, settings)
    return await service.login(body.email, body.password, _client_ip(request))


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    body: RefreshRequest,
    db=Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    service = AuthService(db, settings)
    return await service.refresh(body.refresh_token)


@router.post("/logout", status_code=204)
async def logout(
    body: LogoutRequest,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    await AuthService(db, settings).logout(user.id, body.refresh_token)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return _user_out(user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    body: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> UserOut:
    if body.full_name is not None:
        user.full_name = body.full_name
    await db.commit()
    await db.refresh(user)
    return _user_out(user)


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    await AuthService(db, settings).change_password(
        user, body.current_password, body.new_password
    )
