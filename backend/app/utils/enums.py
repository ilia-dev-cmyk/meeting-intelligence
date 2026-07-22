import enum


class Role(str, enum.Enum):
    admin = "admin"
    user = "user"


class MeetingStatus(str, enum.Enum):
    queued = "queued"
    uploaded = "uploaded"
    transcribing = "transcribing"
    summarizing = "summarizing"
    embedding = "embedding"
    finished = "finished"
    failed = "failed"


PIPELINE_PROGRESS: dict[MeetingStatus, int] = {
    MeetingStatus.queued: 5,
    MeetingStatus.uploaded: 10,
    MeetingStatus.transcribing: 25,
    MeetingStatus.summarizing: 55,
    MeetingStatus.embedding: 80,
    MeetingStatus.finished: 100,
    MeetingStatus.failed: -1,
}
