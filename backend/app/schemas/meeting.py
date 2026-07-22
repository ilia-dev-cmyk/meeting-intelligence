from pydantic import BaseModel, ConfigDict

from app.schemas.auth import ActionItem, SentimentResult


class MeetingListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    status: str
    language: str | None = None
    duration_seconds: float | None = None
    cost_usd: float
    created_at: str


class MeetingDetail(MeetingListItem):
    summary: str | None = None
    action_items: list[ActionItem] = []
    topics: list[str] = []
    sentiment: SentimentResult = SentimentResult()
    word_count: int = 0
    processing_seconds: float | None = None
    error: str | None = None
    original_filename: str | None = None
    chunks_count: int = 0


class TranscriptOut(BaseModel):
    meeting_id: str
    transcript: str


class MeetingStatusOut(BaseModel):
    meeting_id: str
    status: str
    progress: int
    error: str | None = None
