import uuid

from sqlalchemy import Float, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

import app.models.base as base_module  # noqa: F401  (ensure Base import graph)
from app.config import get_settings
from app.models.base import Base, UUIDPrimaryKeyMixin

try:
    from pgvector.sqlalchemy import Vector

    _EMBEDDING_TYPE = Vector(get_settings().embedding_dimensions)
except Exception:  # pragma: no cover - pgvector always installed in real envs
    from sqlalchemy import JSON

    _EMBEDDING_TYPE = JSON


class TranscriptChunk(UUIDPrimaryKeyMixin, Base):
    """A chunk of a transcript with its vector embedding (for semantic search/RAG)."""

    __tablename__ = "transcript_chunks"
    __table_args__ = (
        Index("ix_transcript_chunks_meeting_index", "meeting_id", "chunk_index"),
    )

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("meetings.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    end_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding = mapped_column(_EMBEDDING_TYPE, nullable=True)

    meeting = relationship("Meeting", back_populates="chunks", lazy="noload")
