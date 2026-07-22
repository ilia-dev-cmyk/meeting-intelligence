from pydantic import BaseModel, ConfigDict


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    original_filename: str
    extension: str
    content_type: str
    size_bytes: int
    created_at: str


class FileDetail(FileOut):
    download_url: str
    meeting_id: str | None = None


class UploadResponse(BaseModel):
    file: FileOut
    meeting_id: str
    status: str


class AdminFileOut(FileOut):
    owner_email: str | None = None
    meeting_status: str | None = None
