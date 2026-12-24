"""Authenticated conversational AI agent API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.agent.memory import ConversationForbiddenError
from app.agent.orchestrator import AgentOrchestrator, AgentProviderError
from app.api.deps import bearer_scheme, get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas.agent import (
    AgentChatRequest,
    AgentChatResponse,
    ConversationDetailResponse,
    ConversationMessageResponse,
)
from app.services.profile_service import get_or_create_profile

router = APIRouter(prefix="/agent", tags=["agent"])


def _get_orchestrator(request: Request) -> AgentOrchestrator:
    return request.app.state.agent_orchestrator


@router.post("/chat", response_model=AgentChatResponse)
async def agent_chat(
    payload: AgentChatRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> AgentChatResponse:
    """Send a natural-language message to the Twiggy Genie Gemini agent."""
    assert credentials is not None
    profile = get_or_create_profile(db, current_user)
    orchestrator = _get_orchestrator(request)

    try:
        return await orchestrator.chat(
            user_id=current_user.id,
            bearer_token=credentials.credentials,
            profile=profile,
            message=payload.message,
            conversation_id=payload.conversation_id,
        )
    except ConversationForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except AgentProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
            headers=exc.headers or None,
        ) from exc


@router.post("/chat/stream")
async def agent_chat_stream(
    payload: AgentChatRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    """Stream agent response metadata, tool traces, and reply chunks via SSE."""
    assert credentials is not None
    profile = get_or_create_profile(db, current_user)
    orchestrator = _get_orchestrator(request)

    # Pre-check conversation ownership before opening SSE stream so 403 is returned cleanly.
    if payload.conversation_id is not None:
        try:
            orchestrator.conversation_store.get_or_create(current_user.id, payload.conversation_id)
        except ConversationForbiddenError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    return StreamingResponse(
        orchestrator.stream_chat(
            user_id=current_user.id,
            bearer_token=credentials.credentials,
            profile=profile,
            message=payload.message,
            conversation_id=payload.conversation_id,
        ),
        media_type="text/event-stream",
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conversation_id: str,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
) -> ConversationDetailResponse:
    """Retrieve stored messages and pending-confirmation state for the owning user."""
    orchestrator = _get_orchestrator(request)
    try:
        session = orchestrator.conversation_store.get_owned(current_user.id, conversation_id)
    except ConversationForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    pending = session.pending_order
    return ConversationDetailResponse(
        conversation_id=session.conversation_id,
        messages=[
            ConversationMessageResponse(
                role=msg.role,
                content=msg.content,
                timestamp=msg.timestamp,
            )
            for msg in session.messages
        ],
        has_pending_order=pending is not None,
        pending_confirmation_id=pending.confirmation_id if pending is not None else None,
        pending_total_amount=pending.total_amount if pending is not None else None,
        requires_high_value_confirmation=bool(
            pending is not None
            and pending.requires_high_value_confirm
            and pending.standard_confirmed
            and not pending.high_value_confirmed
        ),
    )
