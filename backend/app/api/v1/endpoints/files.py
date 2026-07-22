import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi import File as UploadFileParam
from sqlalchemy import select

from app.api.deps import get_current_user, get_storage
from app.config import Settings, get_settings
from app.core.db import get_db
from app.core.exceptions import PayloadTooLargeError, UnprocessableError
from app.models.file import MediaFile
from app.models.meeting import Meeting
from app.models.user import User
from app.repositories.audit_log import AuditLogRepository
from app.repositories.file import FileRepository
from app.schemas.common import Page, PageParams, pagination_params
from app.schemas.file import FileDetail, FileOut, UploadResponse
from app.services.storage import ObjectStorage
from app.utils.enums import MeetingStatus
from app.workers.tasks import enqueue_processing

router = APIRouter(prefix="/files", tags=["files"])

_CHUNK = 1024 * 1024  # 1 MB


def _file_out(media: MediaFile) -> FileOut:
    return FileOut(
        id=str(media.id),
        original_filename=media.original_filename,
        extension=media.extension,
        content_type=media.content_type,
        size_bytes=media.size_bytes,
        created_at=media.created_at.isoformat(),
    )


async def _read_limited(upload: UploadFile, max_bytes: int) -> bytes:
    buffer = bytearray()
    while chunk := await upload.read(_CHUNK):
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise PayloadTooLargeError(
                f"File exceeds the {max_bytes // (1024 * 1024)} MB limit"
            )
    return bytes(buffer)


@router.post("", response_model=UploadResponse, status_code=202)
async def upload_file(
    request: Request,
    upload: UploadFile = UploadFileParam(...),
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    storage: ObjectStorage = Depends(get_storage),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    filename = upload.filename or "unnamed"
    extension = Path(filename).suffix.lstrip(".").lower()
    if extension not in settings.allowed_extensions:
        raise UnprocessableError(f"Unsupported file type '.{extension}'")

    data = await _read_limited(upload, settings.max_upload_bytes)
    storage_key = f"{user.id}/{uuid.uuid4()}.{extension}"
    await storage.upload(storage_key, data, upload.content_type or "")

    media = MediaFile(
        owner_id=user.id,
        original_filename=filename,
        extension=extension,
        content_type=upload.content_type or "",
        size_bytes=len(data),
        bucket=settings.s3_bucket,
        storage_key=storage_key,
    )
    db.add(media)
    meeting = Meeting(
        owner_id=user.id,
        file=media,
        title=Path(filename).stem[:300] or "Untitled meeting",
        status=MeetingStatus.queued,
    )
    db.add(meeting)
    await AuditLogRepository(db).record(
        "file.upload",
        actor_id=user.id,
        actor_email=user.email,
        target_type="file",
        meta={"filename": filename, "size": len(data)},
        ip=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(meeting)

    enqueue_processing(meeting.id)
    return UploadResponse(
        file=_file_out(media), meeting_id=str(meeting.id), status=meeting.status.value
    )


@router.get("", response_model=Page[FileOut])
async def list_files(
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[FileOut]:
    items, total = await FileRepository(db).list_for_user(user, page.skip, page.limit)
    return Page(
        items=[_file_out(item) for item in items],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )


@router.get("/{file_id}", response_model=FileDetail)
async def get_file(
    file_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    storage: ObjectStorage = Depends(get_storage),
) -> FileDetail:
    media = await FileRepository(db).get_for_user(file_id, user)
    if media is None:
        from app.core.exceptions import NotFoundError

        raise NotFoundError("File not found")
    url = await storage.presign(media.storage_key)
    result = await db.execute(
        select(Meeting.id).where(Meeting.file_id == media.id)
    )
    meeting_id = result.scalar_one_or_none()
    return FileDetail(
        **_file_out(media).model_dump(),
        download_url=url,
        meeting_id=str(meeting_id) if meeting_id else None,
    )


@router.delete("/{file_id}", status_code=204)
async def delete_file(
    file_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    storage: ObjectStorage = Depends(get_storage),
) -> None:
    repo = FileRepository(db)
    media = await repo.get_for_user(file_id, user)
    if media is None:
        from app.core.exceptions import NotFoundError

        raise NotFoundError("File not found")
    await storage.delete(media.storage_key)
    await repo.delete(media)
    await AuditLogRepository(db).record(
        "file.delete",
        actor_id=user.id,
        actor_email=user.email,
        target_type="file",
        target_id=str(file_id),
        ip=request.client.host if request.client else None,
    )
    await db.commit()
