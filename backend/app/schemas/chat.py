from pydantic import BaseModel, ConfigDict, Field


class CreateSessionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    meeting_id: str | None = None


class ChatQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None
    meeting_id: str | None = None


class SourceOut(BaseModel):
    ref: int
    meeting_id: str
    meeting_title: str
    chunk_index: int
    start_time: float | None = None
    snippet: str
    score: float


class ChatAnswerOut(BaseModel):
    session_id: str
    message_id: str
    answer: str
    sources: list[SourceOut] = []


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    meeting_id: str | None = None
    created_at: str


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    sources: list | None = None
    created_at: str
