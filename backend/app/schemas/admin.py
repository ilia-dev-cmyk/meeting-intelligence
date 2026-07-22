from pydantic import BaseModel, ConfigDict

from app.utils.enums import Role


class AdminUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: str


class AdminUserUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor_id: str | None = None
    actor_email: str | None = None
    action: str
    target_type: str | None = None
    target_id: str | None = None
    meta: dict = {}
    ip: str | None = None
    created_at: str


class ComponentHealth(BaseModel):
    name: str
    ok: bool
    latency_ms: float | None = None
    detail: str | None = None


class ReadinessOut(BaseModel):
    status: str
    components: list[ComponentHealth]
