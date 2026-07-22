from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)
    full_name: str = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # access-token lifetime, seconds


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: str


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=64)


# --- pipeline-shaped AI outputs ---

class ActionItem(BaseModel):
    task: str
    assignee: str | None = None
    deadline: str | None = None
    status: str = "pending"


class SentimentResult(BaseModel):
    label: str = "neutral"  # positive | neutral | negative | mixed
    score: float = 0.5


class MeetingAnalysis(BaseModel):
    summary: str = ""
    action_items: list[ActionItem] = []
    topics: list[str] = []
    sentiment: SentimentResult = SentimentResult()
