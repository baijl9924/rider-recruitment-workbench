"""Stations, Quota Management, and Haversine + Remaining Quota Recommendation endpoints."""

from __future__ import annotations

import datetime
import json
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import CandidatePrincipal, StaffPrincipal, require_staff, require_staff_or_candidate, require_write_staff
from app.core.errors import AppError
from app.db.models import Booking, Station, utcnow
from app.db.session import get_db_session
from app.schemas.contracts import (
    StationCreateRequest,
    StationQuotaUpdateRequest,
    StationRecommendationResponse,
    StationResponse,
)
from app.services import booking_service

router = APIRouter(tags=["Stations & Recommendation"])


@router.get("/stations/recommend", response_model=StationRecommendationResponse)
async def recommend_stations_endpoint(
    lat: float = Query(..., ge=-90.0, le=90.0, description="Candidate latitude (WGS84)"),
    lng: float = Query(..., ge=-180.0, le=180.0, description="Candidate longitude (WGS84)"),
    date: datetime.date | None = Query(default=None, description="Target interview date (YYYY-MM-DD)"),
    limit: int = Query(default=10, ge=1, le=50),
    _principal: StaffPrincipal | CandidatePrincipal = Depends(require_staff_or_candidate),
    session: AsyncSession = Depends(get_db_session),
) -> StationRecommendationResponse:
    return await booking_service.recommend_stations(
        session,
        lat=lat,
        lng=lng,
        target_date=date,
        limit=limit,
    )


@router.get("/stations", response_model=list[StationResponse])
async def list_stations_endpoint(
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[StationResponse]:
    stations = list((await session.execute(select(Station).order_by(Station.id.asc()))).scalars().all())
    counts_rows = (
        await session.execute(
            select(Booking.station_id, func.count(Booking.id))
            .where(Booking.status == "booked")
            .group_by(Booking.station_id)
        )
    ).all()
    counts = {r[0]: int(r[1]) for r in counts_rows}
    return [booking_service.station_to_response(s, active_bookings_count=counts.get(s.id, 0)) for s in stations]


@router.post("/stations", response_model=StationResponse, status_code=201)
async def create_station_endpoint(
    body: StationCreateRequest,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> StationResponse:
    station_id = body.id or f"st_{uuid.uuid4().hex[:8]}"
    existing = await session.get(Station, station_id)
    if existing is not None:
        raise AppError(409, "STATION_EXISTS", f"Station '{station_id}' already exists.")
    st = Station(
        id=station_id,
        name=body.name,
        city=body.city,
        district=body.district,
        address=body.address,
        lat=body.lat,
        lng=body.lng,
        open_quota=body.open_quota,
        daily_slot_capacity=body.daily_slot_capacity,
        slot_hours_json=json.dumps(body.slot_hours, ensure_ascii=False),
        is_active=True,
    )
    session.add(st)
    await session.commit()
    await session.refresh(st)
    return booking_service.station_to_response(st, active_bookings_count=0)


@router.patch("/stations/{station_id}/quota", response_model=StationResponse)
async def update_station_quota_endpoint(
    station_id: str,
    body: StationQuotaUpdateRequest,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> StationResponse:
    st = await session.get(Station, station_id)
    if st is None:
        raise AppError(404, "STATION_NOT_FOUND", f"Station '{station_id}' not found.")
    data = body.model_dump(exclude_unset=True)
    if "open_quota" in data and data["open_quota"] is not None:
        st.open_quota = data["open_quota"]
    if "daily_slot_capacity" in data and data["daily_slot_capacity"] is not None:
        st.daily_slot_capacity = data["daily_slot_capacity"]
    if "slot_hours" in data and data["slot_hours"] is not None:
        st.slot_hours_json = json.dumps(data["slot_hours"], ensure_ascii=False)
    if "is_active" in data and data["is_active"] is not None:
        st.is_active = data["is_active"]
    st.updated_at = utcnow()
    await session.commit()
    await session.refresh(st)

    active_cnt = int(
        (
            await session.execute(
                select(func.count(Booking.id)).where(Booking.station_id == station_id, Booking.status == "booked")
            )
        ).scalar_one()
        or 0
    )
    return booking_service.station_to_response(st, active_bookings_count=active_cnt)
