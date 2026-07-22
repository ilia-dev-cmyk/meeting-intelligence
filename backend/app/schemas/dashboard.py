from pydantic import BaseModel


class OverviewOut(BaseModel):
    total_files: int
    total_meetings: int
    finished: int
    failed: int
    in_progress: int
    total_processing_seconds: float
    avg_processing_seconds: float
    total_cost_usd: float
    storage_bytes: int
    total_users: int | None = None  # admin only


class TimeseriesPoint(BaseModel):
    date: str
    files: int
    processing_seconds: float
    cost_usd: float


class TimeseriesOut(BaseModel):
    days: int
    points: list[TimeseriesPoint]
