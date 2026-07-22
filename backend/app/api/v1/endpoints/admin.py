import uuid

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import get_admin, get_storage
from app.core.db import get_db
from app.core.exceptions import ConflictError, NotFoundError
from app.models.user import User
from app.repositories.audit_log import AuditLogRepository
from app.repositories.file import FileRepository
from app.repositories.user import UserRepository
from app.schemas.admin import AdminUserOut, AdminUserUpdate, AuditLogOut
from app.schemas.common import Page, PageParams, pagination_params
from app.schemas.file import AdminFileOut
from app.services.storage import ObjectStorage

router = APIRouter(prefix="/admin", tags=["admin"])


def _admin_user_out(user: User) -> AdminUserOut:
    return AdminUserOut(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.isoformat(),
    )


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/users", response_model=Page[AdminUserOut])
async def list_users(
    admin: User = Depends(get_admin),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[AdminUserOut]:
    items, total = await UserRepository(db).list(page.skip, page.limit)
    return Page(
        items=[_admin_user_out(u) for u in items],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def update_user(
    user_id: uuid.UUID,
    body: AdminUserUpdate,
    request: Request,
    admin: User = Depends(get_admin),
    db=Depends(get_db),
) -> AdminUserOut:
    repo = UserRepository(db)
    target = await repo.get(user_id)
    if target is None:
        raise NotFoundError("User not found")
    changes = body.model_dump(exclude_none=True)
    if "role" in changes:
        if target.id == admin.id and body.role is not None and body.role != admin.role:
            raise ConflictError("You cannot change your own role")
        target.role = body.role
    if "is_active" in changes:
        if target.id == admin.id and body.is_active is False:
            raise ConflictError("You cannot deactivate your own account")
        target.is_active = body.is_active
    await AuditLogRepository(db).record(
        "admin.user_update",
        actor_id=admin.id,
        actor_email=admin.email,
        target_type="user",
        target_id=str(target.id),
        meta={"changes": {k: str(v) for k, v in changes.items()}},
        ip=_ip(request),
    )
    await db.commit()
    await db.refresh(target)
    return _admin_user_out(target)


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: uuid.UUID,
    request: Request,
    admin: User = Depends(get_admin),
    db=Depends(get_db),
) -> None:
    repo = UserRepository(db)
    target = await repo.get(user_id)
    if target is None:
        raise NotFoundError("User not found")
    if target.id == admin.id:
        raise ConflictError("You cannot delete your own account")
    await repo.delete(target)
    await AuditLogRepository(db).record(
        "admin.user_delete",
        actor_id=admin.id,
        actor_email=admin.email,
        target_type="user",
        target_id=str(user_id),
        ip=_ip(request),
    )
    await db.commit()


@router.get("/files", response_model=Page[AdminFileOut])
async def list_all_files(
    admin: User = Depends(get_admin),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[AdminFileOut]:
    rows, total = await FileRepository(db).list_all_with_owner(page.skip, page.limit)
    items = [
        AdminFileOut(
            id=str(media.id),
            original_filename=media.original_filename,
            extension=media.extension,
            content_type=media.content_type,
            size_bytes=media.size_bytes,
            created_at=media.created_at.isoformat(),
            owner_email=email,
            meeting_status=status.value if status else None,
        )
        for media, email, status in rows
    ]
    return Page(items=items, total=total, skip=page.skip, limit=page.limit)


@router.delete("/files/{file_id}", status_code=204)
async def admin_delete_file(
    file_id: uuid.UUID,
    request: Request,
    admin: User = Depends(get_admin),
    db=Depends(get_db),
    storage: ObjectStorage = Depends(get_storage),
) -> None:
    repo = FileRepository(db)
    media = await repo.get(file_id)
    if media is None:
        raise NotFoundError("File not found")
    await storage.delete(media.storage_key)
    await repo.delete(media)
    await AuditLogRepository(db).record(
        "admin.file_delete",
        actor_id=admin.id,
        actor_email=admin.email,
        target_type="file",
        target_id=str(file_id),
        ip=_ip(request),
    )
    await db.commit()


@router.get("/logs", response_model=Page[AuditLogOut])
async def list_logs(
    action: str | None = Query(None),
    actor_id: uuid.UUID | None = Query(None),
    admin: User = Depends(get_admin),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[AuditLogOut]:
    items, total = await AuditLogRepository(db).list(
        action=action, actor_id=actor_id, skip=page.skip, limit=page.limit
    )
    return Page(
        items=[
            AuditLogOut(
                id=str(log.id),
                actor_id=str(log.actor_id) if log.actor_id else None,
                actor_email=log.actor_email,
                action=log.action,
                target_type=log.target_type,
                target_id=log.target_id,
                meta=log.meta or {},
                ip=log.ip,
                created_at=log.created_at.isoformat(),
            )
            for log in items
        ],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )
