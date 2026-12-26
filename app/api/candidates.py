"""Candidate CRUD, strict state transitions, field-edit audit trail, and one-time Vault phone reveal."""

from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import StaffPrincipal, require_staff, require_write_staff
from app.db.models import Booking, Candidate, CandidateFieldEdit, Lead, OutboxEvent, Station
from app.db.session import get_db_session
from app.schemas.contracts import (
    CandidateCreateRequest,
    CandidateDetailResponse,
    CandidateFieldEditItem,
    CandidateListResponse,
    CandidateResponse,
    CandidateTransitionRequest,
    CandidateUpdateRequest,
    RevealPhoneRequest,
    RevealPhoneResponse,
    WorkbenchSummaryResponse,
)
from app.services import candidate_service

router = APIRouter(tags=["Candidates & Workbench"])


@router.get("/workbench/summary", response_model=WorkbenchSummaryResponse)
async def get_workbench_summary(
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> WorkbenchSummaryResponse:
    status_rows = (await session.execute(select(Candidate.status, func.count(Candidate.id)).group_by(Candidate.status))).all()
    by_status = {r[0]: int(r[1]) for r in status_rows}
    total_candidates = sum(by_status.values())

    today = datetime.date.today()
    day_start = datetime.datetime(today.year, today.month, today.day, tzinfo=datetime.timezone.utc)
    day_end = day_start + datetime.timedelta(days=1)
    today_bookings = int(
        (
            await session.execute(
                select(func.count(Booking.id)).where(
                    Booking.status == "booked",
                    Booking.slot_start >= day_start,
                    Booking.slot_start < day_end,
                )
            )
        ).scalar_one()
        or 0
    )
    total_open_quota = int(
        (await session.execute(select(func.coalesce(func.sum(Station.open_quota), 0)).where(Station.is_active.is_(True)))).scalar_one()
        or 0
    )
    total_leads = int((await session.execute(select(func.count(Lead.id)))).scalar_one() or 0)
    outbox_pending = int(
        (await session.execute(select(func.count(OutboxEvent.id)).where(OutboxEvent.status.in_(["pending", "retrying"])))).scalar_one()
        or 0
    )
    outbox_delivered = int(
        (await session.execute(select(func.count(OutboxEvent.id)).where(OutboxEvent.status == "delivered"))).scalar_one()
        or 0
    )
    return WorkbenchSummaryResponse(
        total_candidates=total_candidates,
        by_status=by_status,
        handoff_pending=by_status.get("handoff", 0),
        today_bookings=today_bookings,
        total_open_quota=total_open_quota,
        total_leads=total_leads,
        outbox_pending=outbox_pending,
        outbox_delivered=outbox_delivered,
    )


@router.post("/candidates", response_model=CandidateResponse, status_code=201)
async def create_candidate_endpoint(
    body: CandidateCreateRequest,
    request: Request,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> CandidateResponse:
    return await candidate_service.create_candidate(
        session,
        req=body,
        vault=request.app.state.vault_client,
    )


@router.get("/candidates", response_model=CandidateListResponse)
async def list_candidates_endpoint(
    q: str | None = Query(default=None, description="Search masked name/phone, area, summary, or ID"),
    status: str | None = Query(default=None),
    source_channel: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    assigned_recruiter_id: str | None = Query(default=None),
    min_intent_score: int | None = Query(default=None, ge=0, le=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> CandidateListResponse:
    items, total = await candidate_service.list_candidates(
        session,
        q=q,
        status=status,
        source_channel=source_channel,
        station_id=station_id,
        assigned_recruiter_id=assigned_recruiter_id,
        min_intent_score=min_intent_score,
        page=page,
        page_size=page_size,
    )
    return CandidateListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/candidates/{candidate_id}", response_model=CandidateDetailResponse)
async def get_candidate_endpoint(
    candidate_id: str,
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> CandidateDetailResponse:
    return await candidate_service.get_candidate_detail(session, candidate_id=candidate_id)


@router.patch("/candidates/{candidate_id}", response_model=CandidateDetailResponse)
async def update_candidate_endpoint(
    candidate_id: str,
    body: CandidateUpdateRequest,
    staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> CandidateDetailResponse:
    return await candidate_service.update_candidate_fields(
        session,
        candidate_id=candidate_id,
        req=body,
        staff=staff,
    )


@router.post("/candidates/{candidate_id}/transition", response_model=CandidateResponse)
async def transition_candidate_endpoint(
    candidate_id: str,
    body: CandidateTransitionRequest,
    staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> CandidateResponse:
    return await candidate_service.transition_candidate_status(
        session,
        candidate_id=candidate_id,
        req=body,
        staff=staff,
    )


@router.post("/candidates/{candidate_id}/reveal-phone", response_model=RevealPhoneResponse)
async def reveal_candidate_phone_endpoint(
    candidate_id: str,
    body: RevealPhoneRequest,
    request: Request,
    response: Response,
    staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> RevealPhoneResponse:
    """One-time plaintext phone reveal via Task 5 Vault detokenize (mandatory reason, audit-logged, no-store)."""
    auth_hdr = request.headers.get("authorization", "")
    caller_jwt = auth_hdr.split(" ", 1)[1].strip() if auth_hdr.lower().startswith("bearer ") else None
    result = await candidate_service.reveal_candidate_phone(
        session,
        candidate_id=candidate_id,
        reason=body.reason,
        staff=staff,
        vault=request.app.state.vault_client,
        approval_id=body.approval_id,
        caller_bearer_token=caller_jwt,
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["Pragma"] = "no-cache"
    return result


@router.get("/candidates/{candidate_id}/edits", response_model=list[CandidateFieldEditItem])
async def list_candidate_edits_endpoint(
    candidate_id: str,
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[CandidateFieldEditItem]:
    rows = list(
        (
            await session.execute(
                select(CandidateFieldEdit)
                .where(CandidateFieldEdit.candidate_id == candidate_id)
                .order_by(CandidateFieldEdit.edited_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        CandidateFieldEditItem(
            id=e.id,
            candidate_id=e.candidate_id,
            field_name=e.field_name,
            old_value=e.old_value,
            new_value=e.new_value,
            editor_id=e.editor_id,
            editor_name=e.editor_name,
            editor_emp_no=e.editor_emp_no,
            edit_reason=e.edit_reason,
            edited_at=e.edited_at,
        )
        for e in rows
    ]
