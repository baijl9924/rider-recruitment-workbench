"""Concurrency-safe Interview Bookings & Day/Week Schedule endpoints."""

from __future__ import annotations

import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    CandidatePrincipal,
    StaffPrincipal,
    require_staff,
    require_staff_or_candidate,
    require_write_staff,
)
from app.db.models import Booking, Candidate, Station
from app.db.session import get_db_session
from app.schemas.contracts import (
    BookingCancelRequest,
    BookingCompleteRequest,
    BookingCreateRequest,
    BookingRescheduleRequest,
    BookingResponse,
    InterviewScheduleResponse,
)
from app.services import booking_service

router = APIRouter(tags=["Bookings & Schedules"])


@router.get("/bookings", response_model=list[BookingResponse])
async def list_bookings_endpoint(
    station_id: str | None = Query(default=None),
    candidate_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[BookingResponse]:
    stmt = select(Booking)
    if station_id:
        stmt = stmt.where(Booking.station_id == station_id)
    if candidate_id:
        stmt = stmt.where(Booking.candidate_id == candidate_id)
    if status:
        stmt = stmt.where(Booking.status == status)
    rows = list((await session.execute(stmt.order_by(Booking.slot_start.asc()).limit(limit))).scalars().all())
    st_map = {r[0]: r[1] for r in (await session.execute(select(Station.id, Station.name))).all()}
    cand_map: dict[str, Candidate] = {}
    if rows:
        cids = list({b.candidate_id for b in rows})
        cand_map = {c.id: c for c in (await session.execute(select(Candidate).where(Candidate.id.in_(cids)))).scalars().all()}
    return [
        BookingResponse(
            id=b.id,
            candidate_id=b.candidate_id,
            station_id=b.station_id,
            slot_start=b.slot_start,
            slot_end=b.slot_end,
            status=b.status,  # type: ignore[arg-type]
            notes=b.notes,
            created_by=b.created_by,
            candidate_name_masked=cand_map[b.candidate_id].name_masked if b.candidate_id in cand_map else None,
            candidate_phone_masked=cand_map[b.candidate_id].phone_masked if b.candidate_id in cand_map else None,
            station_name=st_map.get(b.station_id),
            created_at=b.created_at,
            updated_at=b.updated_at,
        )
        for b in rows
    ]


@router.post("/bookings", response_model=BookingResponse, status_code=201)
async def create_booking_endpoint(
    body: BookingCreateRequest,
    request: Request,
    principal: StaffPrincipal | CandidatePrincipal = Depends(require_staff_or_candidate),
    session: AsyncSession = Depends(get_db_session),
) -> BookingResponse:
    actor = principal.user_id if isinstance(principal, StaffPrincipal) else f"candidate:{principal.candidate_id}"
    return await booking_service.create_booking(
        session,
        database_url=request.app.state.settings.database_url,
        req=body,
        actor_id=actor,
    )


@router.patch("/bookings/{booking_id}/reschedule", response_model=BookingResponse)
async def reschedule_booking_endpoint(
    booking_id: str,
    body: BookingRescheduleRequest,
    request: Request,
    staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> BookingResponse:
    return await booking_service.reschedule_booking(
        session,
        database_url=request.app.state.settings.database_url,
        booking_id=booking_id,
        req=body,
        actor_id=staff.user_id,
    )


@router.post("/bookings/{booking_id}/cancel", response_model=BookingResponse)
async def cancel_booking_endpoint(
    booking_id: str,
    body: BookingCancelRequest,
    request: Request,
    principal: StaffPrincipal | CandidatePrincipal = Depends(require_staff_or_candidate),
    session: AsyncSession = Depends(get_db_session),
) -> BookingResponse:
    actor = principal.user_id if isinstance(principal, StaffPrincipal) else f"candidate:{principal.candidate_id}"
    return await booking_service.cancel_booking(
        session,
        database_url=request.app.state.settings.database_url,
        booking_id=booking_id,
        req=body,
        actor_id=actor,
    )


@router.post("/bookings/{booking_id}/complete", response_model=BookingResponse)
async def complete_booking_endpoint(
    booking_id: str,
    body: BookingCompleteRequest,
    staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> BookingResponse:
    return await booking_service.complete_booking(
        session,
        booking_id=booking_id,
        req=body,
        actor_id=staff.user_id,
    )


@router.get("/schedules", response_model=InterviewScheduleResponse)
async def get_interview_schedule_endpoint(
    view: Literal["day", "week"] = Query(default="week"),
    date: datetime.date | None = Query(default=None, description="Anchor date YYYY-MM-DD"),
    station_id: str | None = Query(default=None),
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> InterviewScheduleResponse:
    return await booking_service.get_interview_schedule(
        session,
        view=view,
        target_date=date,
        station_id=station_id,
    )
