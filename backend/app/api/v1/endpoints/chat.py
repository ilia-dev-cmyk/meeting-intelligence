import uuid

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user, get_embeddings, get_llm
from app.config import Settings, get_settings
from app.core.db import get_db
from app.core.exceptions import NotFoundError
from app.models.user import User
from app.repositories.chat import ChatRepository
from app.schemas.chat import (
    ChatAnswerOut,
    ChatQueryRequest,
    CreateSessionRequest,
    MessageOut,
    SessionOut,
    SourceOut,
)
from app.schemas.common import Page, PageParams, pagination_params
from app.services.embeddings import EmbeddingProvider
from app.services.llm import LLMClient
from app.services.rag import RagService

router = APIRouter(prefix="/chat", tags=["chat"])


def _session_out(session) -> SessionOut:
    return SessionOut(
        id=str(session.id),
        title=session.title,
        meeting_id=str(session.meeting_id) if session.meeting_id else None,
        created_at=session.created_at.isoformat(),
    )


def _message_out(message) -> MessageOut:
    return MessageOut(
        id=str(message.id),
        role=message.role,
        content=message.content,
        sources=message.sources,
        created_at=message.created_at.isoformat(),
    )


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def create_session(
    body: CreateSessionRequest,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
) -> SessionOut:
    repo = ChatRepository(db)
    meeting_id = uuid.UUID(body.meeting_id) if body.meeting_id else None
    session = await repo.create_session(user.id, body.title or "New chat", meeting_id)
    await db.commit()
    return _session_out(session)


@router.get("/sessions", response_model=Page[SessionOut])
async def list_sessions(
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[SessionOut]:
    items, total = await ChatRepository(db).list_sessions(user.id, page.skip, page.limit)
    return Page(
        items=[_session_out(s) for s in items],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )


@router.get("/sessions/{session_id}/messages", response_model=Page[MessageOut])
async def list_messages(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    page: PageParams = Depends(pagination_params),
) -> Page[MessageOut]:
    repo = ChatRepository(db)
    session = await repo.get_session(session_id, user.id)
    if session is None:
        raise NotFoundError("Chat session not found")
    items, total = await repo.list_messages(session.id, page.skip, page.limit)
    return Page(
        items=[_message_out(m) for m in items],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )


@router.post("/query", response_model=ChatAnswerOut)
async def ask(
    body: ChatQueryRequest,
    user: User = Depends(get_current_user),
    db=Depends(get_db),
    embeddings: EmbeddingProvider = Depends(get_embeddings),
    llm: LLMClient = Depends(get_llm),
    settings: Settings = Depends(get_settings),
) -> ChatAnswerOut:
    repo = ChatRepository(db)
    if body.session_id:
        session = await repo.get_session(uuid.UUID(body.session_id), user.id)
        if session is None:
            raise NotFoundError("Chat session not found")
    else:
        meeting_id = uuid.UUID(body.meeting_id) if body.meeting_id else None
        session = await repo.create_session(
            user.id, body.question[:80], meeting_id
        )

    scope = uuid.UUID(body.meeting_id) if body.meeting_id else session.meeting_id
    rag = RagService(embeddings, llm, settings)
    result = await rag.answer(db, user, body.question, meeting_id=scope)

    await repo.add_message(session.id, "user", body.question)
    assistant = await repo.add_message(session.id, "assistant", result.answer, result.sources)
    await db.commit()

    return ChatAnswerOut(
        session_id=str(session.id),
        message_id=str(assistant.id),
        answer=result.answer,
        sources=[SourceOut.model_validate(s) for s in result.sources],
    )
