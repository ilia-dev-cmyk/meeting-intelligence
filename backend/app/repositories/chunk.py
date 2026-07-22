import uuid

from sqlalchemy import delete, func, select

from app.models.chunk import TranscriptChunk
from app.models.meeting import Meeting
from app.repositories.base import BaseRepository


class ChunkRepository(BaseRepository[TranscriptChunk]):
    model = TranscriptChunk

    async def bulk_create(self, chunks: list[TranscriptChunk]) -> None:
        self.session.add_all(chunks)
        await self.session.flush()

    async def delete_for_meeting(self, meeting_id: uuid.UUID) -> None:
        await self.session.execute(
            delete(TranscriptChunk).where(TranscriptChunk.meeting_id == meeting_id)
        )
        await self.session.flush()

    async def count_for_meeting(self, meeting_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(TranscriptChunk)
            .where(TranscriptChunk.meeting_id == meeting_id)
        )
        return result.scalar_one()

    async def similarity_search(
        self,
        embedding: list[float],
        owner_id: uuid.UUID | None,
        meeting_id: uuid.UUID | None = None,
        limit: int = 6,
    ) -> list[tuple[TranscriptChunk, str, float]]:
        """Cosine-similarity search; returns (chunk, meeting_title, distance)."""
        distance = TranscriptChunk.embedding.cosine_distance(embedding).label("distance")
        stmt = (
            select(TranscriptChunk, Meeting.title, distance)
            .join(Meeting, TranscriptChunk.meeting_id == Meeting.id)
            .where(TranscriptChunk.embedding.is_not(None))
            .order_by(distance)
            .limit(limit)
        )
        if owner_id is not None:
            stmt = stmt.where(TranscriptChunk.owner_id == owner_id)
        if meeting_id is not None:
            stmt = stmt.where(TranscriptChunk.meeting_id == meeting_id)
        result = await self.session.execute(stmt)
        return [(row[0], row[1], float(row[2])) for row in result.all()]
