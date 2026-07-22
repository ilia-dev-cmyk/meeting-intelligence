"""RAG: retrieve relevant transcript chunks (pgvector) then answer with citations."""

import uuid
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.metrics import RAG_QUERIES
from app.models.user import User
from app.repositories.chunk import ChunkRepository
from app.services.embeddings import EmbeddingProvider
from app.services.llm import LLMClient, record_llm_usage

_SYSTEM_PROMPT = """You are an AI meeting assistant. Answer the user's question ONLY using
the provided meeting transcript context. Be concise and specific. When you use information,
cite it like [1], [2] matching the context references. If the context does not contain the
answer, say so clearly."""

_NO_CONTEXT_ANSWER = (
    "I couldn't find any relevant information in your processed meetings to answer that. "
    "Upload and process a meeting first, then ask again."
)


@dataclass
class RagAnswer:
    answer: str
    sources: list[dict] = field(default_factory=list)


class RagService:
    def __init__(self, embeddings: EmbeddingProvider, llm: LLMClient, settings: Settings):
        self._embeddings = embeddings
        self._llm = llm
        self._settings = settings

    async def answer(
        self,
        db: AsyncSession,
        user: User,
        question: str,
        meeting_id: uuid.UUID | None = None,
    ) -> RagAnswer:
        owner_scope = None if user.role.value == "admin" else user.id
        query_embedding = (await self._embeddings.embed([question]))[0]
        rows = await ChunkRepository(db).similarity_search(
            query_embedding,
            owner_id=owner_scope,
            meeting_id=meeting_id,
            limit=self._settings.rag_top_k,
        )
        if not rows:
            RAG_QUERIES.labels(result="no_context").inc()
            return RagAnswer(answer=_NO_CONTEXT_ANSWER, sources=[])

        context_blocks, sources = [], []
        for idx, (chunk, meeting_title, distance) in enumerate(rows, start=1):
            context_blocks.append(f"[{idx}] ({meeting_title}) {chunk.text}")
            sources.append(
                {
                    "ref": idx,
                    "meeting_id": str(chunk.meeting_id),
                    "meeting_title": meeting_title,
                    "chunk_index": chunk.chunk_index,
                    "start_time": chunk.start_time,
                    "snippet": chunk.text[:220],
                    "score": round(max(0.0, 1.0 - distance), 4),
                }
            )
        prompt = "Context:\n" + "\n\n".join(context_blocks) + f"\n\nQuestion: {question}"
        response = await self._llm.complete(_SYSTEM_PROMPT, prompt, json_mode=False)
        record_llm_usage("rag", self._llm.provider_name, response)
        RAG_QUERIES.labels(result="answered").inc()
        return RagAnswer(answer=response.text, sources=sources)
