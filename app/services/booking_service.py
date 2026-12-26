"""Station Recommendation (Haversine + quota) & Concurrency-Safe Interview Booking Service."""

from __future__ import annotations

import datetime
import json
import math
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.state_machine import validate_transition
from app.db.models import Booking, Candidate, Station, utcnow
from app.db.session import booking_concurrency_guard
from app.schemas.contracts import (
    BookableSlotItem,
    BookingCancelRequest,
    BookingCompleteRequest,
    BookingCreateRequest,
    BookingRescheduleRequest,
    BookingResponse,
    InterviewScheduleResponse,
    ScheduleDayGroup,
    StationRecommendationItem,
    StationRecommendationResponse,
    StationResponse,
)
from app.services.outbox_service import enqueue_outbox_event

WEEKDAY_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return round(2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)), 2)


def _normalize_dt(dt: datetime.datetime) -> datetime.datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def _station_slots(station: Station) -> list[str]:
    try:
        vals = json.loads(station.slot_hours_json)
        return vals if isinstance(vals, list) and vals else ["09:30", "11:00", "14:00", "15:30", "17:00"]
    except (json.JSONDecodeError, TypeError):
        return ["09:30", "11:00", "14:00", "15:30", "17:00"]


def station_to_response(station: Station, *, active_bookings_count: int = 0) -> StationResponse:
    return StationResponse(
        id=station.id,
        name=station.name,
        city=station.city,
        district=station.district,
        address=station.address,
        lat=station.lat,
        lng=station.lng,
        open_quota=station.open_quota,
        daily_slot_capacity=station.daily_slot_capacity,
        slot_hours=_station_slots(station),
        is_active=station.is_active,
        active_bookings_count=active_bookings_count,
        created_at=station.created_at,
        updated_at=station.updated_at,
    )


async def recommend_stations(
    session: AsyncSession,
    *,
    lat: float,
    lng: float,
    target_date: datetime.date | None = None,
    limit: int = 10,
) -> StationRecommendationResponse:
    """Rank active stations by Haversine distance + remaining open_quota and return bookable time slots."""
    day = target_date or datetime.date.today()
    day_start = datetime.datetime(day.year, day.month, day.day, 0, 0, 0, tzinfo=datetime.timezone.utc)
    day_end = day_start + datetime.timedelta(days=1)

    stations = list((await session.execute(select(Station).where(Station.is_active.is_(True)))).scalars().all())

    # Active bookings counts per station (overall and per slot on target_date)
    active_by_station_rows = (
        await session.execute(
            select(Booking.station_id, func.count(Booking.id))
            .where(Booking.status == "booked")
            .group_by(Booking.station_id)
        )
    ).all()
    active_by_station = {r[0]: int(r[1]) for r in active_by_station_rows}

    day_bookings = list(
        (
            await session.execute(
                select(Booking).where(
                    Booking.status == "booked",
                    Booking.slot_start >= day_start,
                    Booking.slot_start < day_end,
                )
            )
        )
        .scalars()
        .all()
    )
    slot_counts: dict[tuple[str, str], int] = {}
    for b in day_bookings:
        dt = _normalize_dt(b.slot_start)
        hhmm = dt.strftime("%H:%M")
        key = (b.station_id, hhmm)
        slot_counts[key] = slot_counts.get(key, 0) + 1

    ranked: list[StationRecommendationItem] = []
    for st in stations:
        dist = haversine_km(lat, lng, st.lat, st.lng)
        # Composite score: stations with open_quota > 0 always outrank full stations;
        # higher score = closer + healthier remaining quota.
        if st.open_quota <= 0:
            score = round(max(0.0, 10.0 - dist * 0.5), 2)
        else:
            proximity_score = 70.0 / (1.0 + dist / 4.0)
            quota_score = min(30.0, float(st.open_quota) * 2.5)
            score = round(proximity_score + quota_score, 2)

        slots: list[BookableSlotItem] = []
        for hhmm in _station_slots(st):
            h, m = (int(x) for x in hhmm.split(":"))
            s_start = datetime.datetime(day.year, day.month, day.day, h, m, 0, tzinfo=datetime.timezone.utc)
            s_end = s_start + datetime.timedelta(minutes=30)
            booked_n = slot_counts.get((st.id, hhmm), 0)
            slot_rem = max(0, min(st.open_quota, st.daily_slot_capacity - booked_n))
            slots.append(
                BookableSlotItem(
                    slot_start=s_start,
                    slot_end=s_end,
                    label=f"{hhmm}-{(s_end).strftime('%H:%M')}",
                    capacity=st.daily_slot_capacity,
                    booked_count=booked_n,
                    remaining=slot_rem,
                    available=slot_rem > 0 and st.open_quota > 0,
                )
            )

        ranked.append(
            StationRecommendationItem(
                station=station_to_response(st, active_bookings_count=active_by_station.get(st.id, 0)),
                distance_km=dist,
                score=score,
                bookable_slots=slots,
            )
        )

    # Sort: available quota first, then highest score (combining distance & quota), then shortest distance
    ranked.sort(key=lambda item: (item.station.open_quota > 0, item.score, -item.distance_km), reverse=True)
    return StationRecommendationResponse(
        origin_lat=lat,
        origin_lng=lng,
        target_date=day.isoformat(),
        items=ranked[:limit],
    )


async def _booking_to_response(session: AsyncSession, b: Booking) -> BookingResponse:
    cand = await session.get(Candidate, b.candidate_id)
    st = await session.get(Station, b.station_id)
    return BookingResponse(
        id=b.id,
        candidate_id=b.candidate_id,
        station_id=b.station_id,
        slot_start=b.slot_start,
        slot_end=b.slot_end,
        status=b.status,  # type: ignore[arg-type]
        notes=b.notes,
        created_by=b.created_by,
        candidate_name_masked=cand.name_masked if cand else None,
        candidate_phone_masked=cand.phone_masked if cand else None,
        station_name=st.name if st else None,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


async def create_booking(
    session: AsyncSession,
    *,
    database_url: str,
    req: BookingCreateRequest,
    actor_id: str,
) -> BookingResponse:
    """Create interview booking with concurrency-safe atomic quota deduction (ZERO overselling)."""
    slot_start = _normalize_dt(req.slot_start)
    slot_end = slot_start + datetime.timedelta(minutes=req.duration_minutes)

    async with booking_concurrency_guard(database_url, req.station_id):
        # PostgreSQL row-level exclusive lock; SQLite serialized cleanly via booking_concurrency_guard
        st_stmt = select(Station).where(Station.id == req.station_id)
        if not database_url.startswith("sqlite"):
            st_stmt = st_stmt.with_for_update()

        station = (await session.execute(st_stmt)).scalar_one_or_none()
        if station is None:
            raise AppError(404, "STATION_NOT_FOUND", f"Station '{req.station_id}' not found.")
        if not station.is_active:
            raise AppError(409, "STATION_INACTIVE", f"Station '{req.station_id}' is inactive.")

        cand = await session.get(Candidate, req.candidate_id)
        if cand is None:
            raise AppError(404, "CANDIDATE_NOT_FOUND", f"Candidate '{req.candidate_id}' not found.")

        # Enforce candidate state machine: only candidates able to enter 'booked' may book
        validate_transition(cand.status, "booked")

        # Prevent duplicate active bookings for the same candidate
        existing_active = (
            await session.execute(
                select(Booking).where(Booking.candidate_id == req.candidate_id, Booking.status == "booked")
            )
        ).scalar_one_or_none()
        if existing_active is not None:
            raise AppError(
                409,
                "CANDIDATE_ALREADY_BOOKED",
                f"Candidate '{req.candidate_id}' already has an active booking '{existing_active.id}'.",
            )

        # Check slot capacity
        slot_booked = int(
            (
                await session.execute(
                    select(func.count(Booking.id)).where(
                        Booking.station_id == req.station_id,
                        Booking.slot_start == slot_start,
                        Booking.status == "booked",
                    )
                )
            ).scalar_one()
            or 0
        )
        if slot_booked >= station.daily_slot_capacity:
            raise AppError(
                409,
                "SLOT_FULL",
                f"Interview slot {slot_start.isoformat()} at station '{req.station_id}' is full.",
            )

        # Atomic conditional quota deduction: guarantees open_quota NEVER drops below 0!
        dec_result = await session.execute(
            update(Station)
            .where(Station.id == req.station_id, Station.open_quota > 0)
            .values(open_quota=Station.open_quota - 1, updated_at=utcnow())
        )
        if (dec_result.rowcount or 0) != 1:
            await session.rollback()
            raise AppError(
                409,
                "QUOTA_EXHAUSTED",
                f"Station '{req.station_id}' has no remaining interview quota (open_quota=0).",
            )

        prev_status = cand.status
        cand.status = "booked"
        cand.station_id = req.station_id
        cand.updated_at = utcnow()

        booking = Booking(
            candidate_id=cand.id,
            station_id=station.id,
            slot_start=slot_start,
            slot_end=slot_end,
            status="booked",
            notes=req.notes,
            created_by=actor_id,
        )
        session.add(booking)
        await session.flush()

        await enqueue_outbox_event(
            session,
            event_type="booking.created",
            aggregate_type="booking",
            aggregate_id=booking.id,
            payload={
                "booking_id": booking.id,
                "candidate_id": cand.id,
                "station_id": station.id,
                "slot_start": slot_start.isoformat(),
                "slot_end": slot_end.isoformat(),
                "status": "booked",
            },
        )
        await enqueue_outbox_event(
            session,
            event_type="candidate.updated",
            aggregate_type="candidate",
            aggregate_id=cand.id,
            payload={
                "candidate_id": cand.id,
                "from_status": prev_status,
                "to_status": "booked",
                "booking_id": booking.id,
                "station_id": station.id,
            },
        )

        await session.commit()
        await session.refresh(booking)

    return await _booking_to_response(session, booking)


async def reschedule_booking(
    session: AsyncSession,
    *,
    database_url: str,
    booking_id: str,
    req: BookingRescheduleRequest,
    actor_id: str,
) -> BookingResponse:
    """Reschedule booking to a new slot and/or station with atomic quota swap."""
    new_start = _normalize_dt(req.slot_start)
    new_end = new_start + datetime.timedelta(minutes=req.duration_minutes)

    existing_peek = await session.get(Booking, booking_id)
    if existing_peek is None:
        raise AppError(404, "BOOKING_NOT_FOUND", f"Booking '{booking_id}' not found.")

    target_station_id = req.station_id or existing_peek.station_id
    async with booking_concurrency_guard(database_url, target_station_id):
        booking = await session.get(Booking, booking_id)
        if booking is None:
            raise AppError(404, "BOOKING_NOT_FOUND", f"Booking '{booking_id}' not found.")
        if booking.status != "booked":
            raise AppError(409, "BOOKING_NOT_ACTIVE", f"Only 'booked' bookings can be rescheduled (got '{booking.status}').")

        old_station_id = booking.station_id
        old_slot_start = booking.slot_start

        # Lock target station (and old station if moving stations)
        lock_ids = sorted({old_station_id, target_station_id})
        st_stmt = select(Station).where(Station.id.in_(lock_ids))
        if not database_url.startswith("sqlite"):
            st_stmt = st_stmt.with_for_update()
        stations = {s.id: s for s in (await session.execute(st_stmt)).scalars().all()}

        new_station = stations.get(target_station_id)
        if new_station is None:
            raise AppError(404, "STATION_NOT_FOUND", f"Station '{target_station_id}' not found.")

        slot_booked = int(
            (
                await session.execute(
                    select(func.count(Booking.id)).where(
                        Booking.station_id == target_station_id,
                        Booking.slot_start == new_start,
                        Booking.status == "booked",
                        Booking.id != booking.id,
                    )
                )
            ).scalar_one()
            or 0
        )
        if slot_booked >= new_station.daily_slot_capacity:
            raise AppError(409, "SLOT_FULL", f"Target slot {new_start.isoformat()} at '{target_station_id}' is full.")

        if target_station_id != old_station_id:
            dec = await session.execute(
                update(Station)
                .where(Station.id == target_station_id, Station.open_quota > 0)
                .values(open_quota=Station.open_quota - 1, updated_at=utcnow())
            )
            if (dec.rowcount or 0) != 1:
                await session.rollback()
                raise AppError(409, "QUOTA_EXHAUSTED", f"Target station '{target_station_id}' has no remaining quota.")
            await session.execute(
                update(Station)
                .where(Station.id == old_station_id)
                .values(open_quota=Station.open_quota + 1, updated_at=utcnow())
            )

        booking.station_id = target_station_id
        booking.slot_start = new_start
        booking.slot_end = new_end
        if req.notes is not None:
            booking.notes = req.notes
        booking.updated_at = utcnow()

        cand = await session.get(Candidate, booking.candidate_id)
        if cand is not None:
            cand.station_id = target_station_id
            cand.updated_at = utcnow()

        await enqueue_outbox_event(
            session,
            event_type="booking.created",
            aggregate_type="booking",
            aggregate_id=booking.id,
            payload={
                "booking_id": booking.id,
                "action": "rescheduled",
                "candidate_id": booking.candidate_id,
                "old_station_id": old_station_id,
                "station_id": target_station_id,
                "old_slot_start": _normalize_dt(old_slot_start).isoformat(),
                "slot_start": new_start.isoformat(),
                "actor_id": actor_id,
            },
        )
        await session.commit()
        await session.refresh(booking)

    return await _booking_to_response(session, booking)


async def cancel_booking(
    session: AsyncSession,
    *,
    database_url: str,
    booking_id: str,
    req: BookingCancelRequest,
    actor_id: str,
) -> BookingResponse:
    """Cancel an active booking, atomically restoring station open_quota and emitting booking.cancelled."""
    peek = await session.get(Booking, booking_id)
    if peek is None:
        raise AppError(404, "BOOKING_NOT_FOUND", f"Booking '{booking_id}' not found.")

    async with booking_concurrency_guard(database_url, peek.station_id):
        booking = await session.get(Booking, booking_id)
        if booking is None:
            raise AppError(404, "BOOKING_NOT_FOUND", f"Booking '{booking_id}' not found.")
        if booking.status != "booked":
            raise AppError(
                409,
                "BOOKING_NOT_ACTIVE",
                f"Cannot cancel booking '{booking_id}' with status '{booking.status}'.",
            )

        booking.status = "cancelled"
        booking.notes = f"{booking.notes} | 取消原因: {req.reason}".strip(" |")
        booking.updated_at = utcnow()

        await session.execute(
            update(Station)
            .where(Station.id == booking.station_id)
            .values(open_quota=Station.open_quota + 1, updated_at=utcnow())
        )

        cand = await session.get(Candidate, booking.candidate_id)
        if cand is not None and cand.status == "booked":
            cand.status = "complete"
            cand.updated_at = utcnow()
            await enqueue_outbox_event(
                session,
                event_type="candidate.updated",
                aggregate_type="candidate",
                aggregate_id=cand.id,
                payload={
                    "candidate_id": cand.id,
                    "from_status": "booked",
                    "to_status": "complete",
                    "reason": req.reason,
                    "booking_id": booking.id,
                },
            )

        await enqueue_outbox_event(
            session,
            event_type="booking.cancelled",
            aggregate_type="booking",
            aggregate_id=booking.id,
            payload={
                "booking_id": booking.id,
                "candidate_id": booking.candidate_id,
                "station_id": booking.station_id,
                "reason": req.reason,
                "actor_id": actor_id,
            },
        )
        await session.commit()
        await session.refresh(booking)

    return await _booking_to_response(session, booking)


async def complete_booking(
    session: AsyncSession,
    *,
    booking_id: str,
    req: BookingCompleteRequest,
    actor_id: str,
) -> BookingResponse:
    booking = await session.get(Booking, booking_id)
    if booking is None:
        raise AppError(404, "BOOKING_NOT_FOUND", f"Booking '{booking_id}' not found.")
    if booking.status != "booked":
        raise AppError(409, "BOOKING_NOT_ACTIVE", f"Booking '{booking_id}' is not active ('{booking.status}').")

    booking.status = req.outcome
    if req.notes:
        booking.notes = f"{booking.notes} | {req.notes}".strip(" |")
    booking.updated_at = utcnow()

    cand = await session.get(Candidate, booking.candidate_id)
    if req.outcome == "done" and cand is not None and cand.status == "booked":
        cand.status = "interviewed"
        cand.updated_at = utcnow()
        await enqueue_outbox_event(
            session,
            event_type="candidate.updated",
            aggregate_type="candidate",
            aggregate_id=cand.id,
            payload={
                "candidate_id": cand.id,
                "from_status": "booked",
                "to_status": "interviewed",
                "booking_id": booking.id,
                "actor_id": actor_id,
            },
        )
    elif req.outcome == "no_show":
        # Release quota on no-show so station can re-book another rider
        await session.execute(
            update(Station)
            .where(Station.id == booking.station_id)
            .values(open_quota=Station.open_quota + 1, updated_at=utcnow())
        )
        await enqueue_outbox_event(
            session,
            event_type="booking.cancelled",
            aggregate_type="booking",
            aggregate_id=booking.id,
            payload={
                "booking_id": booking.id,
                "candidate_id": booking.candidate_id,
                "station_id": booking.station_id,
                "reason": "no_show",
                "actor_id": actor_id,
            },
        )

    await session.commit()
    await session.refresh(booking)
    return await _booking_to_response(session, booking)


async def get_interview_schedule(
    session: AsyncSession,
    *,
    view: str = "week",
    target_date: datetime.date | None = None,
    station_id: str | None = None,
) -> InterviewScheduleResponse:
    ref = target_date or datetime.date.today()
    if view == "day":
        start_d = ref
        end_d = ref
    else:
        start_d = ref - datetime.timedelta(days=ref.weekday())
        end_d = start_d + datetime.timedelta(days=6)

    start_dt = datetime.datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0, tzinfo=datetime.timezone.utc)
    end_dt = datetime.datetime(end_d.year, end_d.month, end_d.day, 0, 0, 0, tzinfo=datetime.timezone.utc) + datetime.timedelta(days=1)

    stmt = select(Booking).where(Booking.slot_start >= start_dt, Booking.slot_start < end_dt)
    if station_id:
        stmt = stmt.where(Booking.station_id == station_id)
    stmt = stmt.order_by(Booking.slot_start.asc())
    rows = list((await session.execute(stmt)).scalars().all())

    cand_map: dict[str, Candidate] = {}
    if rows:
        cids = list({b.candidate_id for b in rows})
        cand_rows = (await session.execute(select(Candidate).where(Candidate.id.in_(cids)))).scalars().all()
        cand_map = {c.id: c for c in cand_rows}
    st_map = {r[0]: r[1] for r in (await session.execute(select(Station.id, Station.name))).all()}

    grouped: dict[str, list[BookingResponse]] = {}
    cur = start_d
    while cur <= end_d:
        grouped[cur.isoformat()] = []
        cur += datetime.timedelta(days=1)

    for b in rows:
        dt = _normalize_dt(b.slot_start)
        dkey = dt.date().isoformat()
        cand = cand_map.get(b.candidate_id)
        if dkey in grouped:
            grouped[dkey].append(
                BookingResponse(
                    id=b.id,
                    candidate_id=b.candidate_id,
                    station_id=b.station_id,
                    slot_start=b.slot_start,
                    slot_end=b.slot_end,
                    status=b.status,  # type: ignore[arg-type]
                    notes=b.notes,
                    created_by=b.created_by,
                    candidate_name_masked=cand.name_masked if cand else None,
                    candidate_phone_masked=cand.phone_masked if cand else None,
                    station_name=st_map.get(b.station_id),
                    created_at=b.created_at,
                    updated_at=b.updated_at,
                )
            )

    days: list[ScheduleDayGroup] = []
    cur = start_d
    while cur <= end_d:
        key = cur.isoformat()
        days.append(ScheduleDayGroup(date=key, weekday=WEEKDAY_ZH[cur.weekday()], bookings=grouped[key]))
        cur += datetime.timedelta(days=1)

    return InterviewScheduleResponse(
        view="day" if view == "day" else "week",
        start_date=start_d.isoformat(),
        end_date=end_d.isoformat(),
        station_id=station_id,
        total_bookings=len(rows),
        days=days,
    )
