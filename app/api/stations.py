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
    ContractSlotDTO,
    ContractStationDTO,
    StationCreateRequest,
    StationQuotaUpdateRequest,
    StationRecommendationResponse,
    StationResponse,
)
from app.services import booking_service

router = APIRouter(tags=["Stations & Recommendation"])

_CITY_ALIASES: dict[str, tuple[str, float, float]] = {
    "beijing": ("北京市", 39.9042, 116.4074),
    "北京市": ("北京市", 39.9042, 116.4074),
    "shanghai": ("上海市", 31.2304, 121.4737),
    "上海市": ("上海市", 31.2304, 121.4737),
    "shenzhen": ("深圳市", 22.5431, 114.0579),
    "深圳市": ("深圳市", 22.5431, 114.0579),
}

_LANDMARK_COORDS: dict[str, tuple[float, float]] = {
    "望京": (39.9970, 116.4760),
    "国贸": (39.9095, 116.4590),
    "中关村": (39.9830, 116.3160),
    "六里桥": (39.8825, 116.3040),
    "张江": (31.2050, 121.6000),
    "浦东": (31.2200, 121.5600),
    "漕河泾": (31.1700, 121.4020),
    "徐汇": (31.1880, 121.4360),
    "莘庄": (31.1128, 121.3852),
    "闵行": (31.1128, 121.3852),
    "静安": (31.2280, 121.4480),
    "南山": (22.5330, 113.9300),
    "福田": (22.5410, 114.0550),
}


def _city_to_id(city_name: str) -> str:
    norm = city_name.strip().lower()
    if "北京" in norm or norm == "beijing":
        return "beijing"
    if "上海" in norm or norm == "shanghai":
        return "shanghai"
    if "深圳" in norm or norm == "shenzhen":
        return "shenzhen"
    return norm


@router.get("/stations/nearby", response_model=list[ContractStationDTO])
async def nearby_stations_contract_endpoint(
    city_id: str | None = Query(default=None),
    area_text: str | None = Query(default=None),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    limit: int = Query(default=5, ge=1, le=50),
    session: AsyncSession = Depends(get_db_session),
) -> list[ContractStationDTO]:
    """Contract v1 nearby stations query (returns flat list ranked by distance + open_quota)."""
    ref_lat, ref_lng = 31.2304, 121.4737
    if lat is not None and lng is not None:
        ref_lat, ref_lng = lat, lng
    elif area_text:
        for kw, coords in _LANDMARK_COORDS.items():
            if kw in area_text:
                ref_lat, ref_lng = coords
                break
    elif city_id and city_id.strip().lower() in _CITY_ALIASES:
        _, ref_lat, ref_lng = _CITY_ALIASES[city_id.strip().lower()]

    rec = await booking_service.recommend_stations(session, lat=ref_lat, lng=ref_lng, limit=50)
    city_norm = _city_to_id(city_id) if city_id else None
    items = [it for it in rec.items if it.station.open_quota > 0]
    if city_norm:
        city_matches = [it for it in items if _city_to_id(it.station.city) == city_norm]
        if city_matches:
            items = city_matches
    return [
        ContractStationDTO(
            id=it.station.id,
            name=it.station.name,
            city_id=_city_to_id(it.station.city),
            district=it.station.district,
            address=it.station.address,
            lat=it.station.lat,
            lng=it.station.lng,
            open_quota=it.station.open_quota,
            distance_km=it.distance_km,
        )
        for it in items[:limit]
    ]


@router.get("/stations/{station_id}/slots", response_model=list[ContractSlotDTO])
async def station_slots_contract_endpoint(
    station_id: str,
    date: datetime.date | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> list[ContractSlotDTO]:
    """Contract v1 bookable interview slots for a specific station."""
    st = await session.get(Station, station_id)
    if st is None:
        raise AppError(404, "STATION_NOT_FOUND", f"Station '{station_id}' not found.")
    target = date or (datetime.date.today() + datetime.timedelta(days=1))
    rec = await booking_service.recommend_stations(session, lat=st.lat, lng=st.lng, target_date=target, limit=50)
    match = next((it for it in rec.items if it.station.id == station_id), None)
    if not match:
        return []
    return [
        ContractSlotDTO(
            station_id=station_id,
            slot_start=sl.slot_start.strftime("%Y-%m-%d %H:%M"),
            remaining_seats=sl.remaining,
        )
        for sl in match.bookable_slots
        if sl.available
    ]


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
