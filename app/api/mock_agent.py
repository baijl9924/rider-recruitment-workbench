"""Contract v1 Task 1 Agent Mock endpoints (POST /agent/sessions & /messages)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.schemas.contracts import (
    AgentMessageRequest,
    AgentMessageResponse,
    AgentSessionCreateRequest,
    AgentSessionCreateResponse,
)
from app.services import agent_mock

router = APIRouter(tags=["Agent Mock (Task 1 Contract v1)"])


@router.post("/agent/sessions", response_model=AgentSessionCreateResponse, status_code=201)
async def create_agent_session_endpoint(
    body: AgentSessionCreateRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> AgentSessionCreateResponse:
    rec = await agent_mock.create_agent_session(
        session,
        candidate_id=body.candidate_id if body else None,
    )
    return AgentSessionCreateResponse(session_id=rec.id)


@router.post("/agent/sessions/{session_id}/messages", response_model=AgentMessageResponse)
async def send_agent_message_endpoint(
    session_id: str,
    body: AgentMessageRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AgentMessageResponse:
    return await agent_mock.process_agent_message(
        session,
        session_id=session_id,
        text=body.text,
    )
