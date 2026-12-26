"""Staff Bearer JWT, Candidate Session Token, and Recruiter directory endpoints."""

from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    DEMO_STAFF_DIRECTORY,
    StaffPrincipal,
    issue_candidate_session_token,
    issue_staff_token,
    require_staff,
)
from app.db.models import Recruiter
from app.db.session import get_db_session
from app.schemas.contracts import (
    CandidateSessionRequest,
    CandidateSessionResponse,
    StaffProfileResponse,
    StaffTokenIssueRequest,
    StaffTokenResponse,
)

router = APIRouter(tags=["Auth & Staff"])


def _watermark_for(name: str, emp_no: str) -> str:
    today_str = datetime.date.today().isoformat()
    return f"{name} · {emp_no} · {today_str}"


@router.get("/auth/demo-staff")
async def list_demo_staff() -> list[dict]:
    """Return synthetic demo staff personas for local workbench one-click login."""
    return [
        {
            "user_id": v["user_id"],
            "name": v["name"],
            "emp_no": v["emp_no"],
            "role": v["role"],
            "region": v["region"],
            "station_id": v["station_id"],
            "watermark_text": _watermark_for(v["name"], v["emp_no"]),
        }
        for v in DEMO_STAFF_DIRECTORY.values()
    ]


@router.post("/auth/staff/token", response_model=StaffTokenResponse)
async def create_staff_token(body: StaffTokenIssueRequest, request: Request) -> StaffTokenResponse:
    preset = DEMO_STAFF_DIRECTORY.get(body.user_id, {})
    role = body.role or preset.get("role", "recruiter")
    name = body.name or preset.get("name") or body.user_id
    emp_no = body.emp_no or preset.get("emp_no") or f"EMP-{body.user_id[-4:].upper()}"
    cities = body.cities if body.cities is not None else preset.get("cities", ["city_sh"])
    stations = body.stations if body.stations is not None else preset.get("stations", [])

    token, expires_in = issue_staff_token(
        user_id=body.user_id,
        role=role,
        name=name,
        emp_no=emp_no,
        cities=cities,
        stations=stations,
        settings=request.app.state.settings,
    )
    return StaffTokenResponse(
        access_token=token,
        expires_in=expires_in,
        staff=StaffProfileResponse(
            user_id=body.user_id,
            name=name,
            emp_no=emp_no,
            role=role,
            cities=cities,
            stations=stations,
            watermark_text=_watermark_for(name, emp_no),
        ),
    )


@router.get("/auth/me", response_model=StaffProfileResponse)
async def get_current_staff(staff: StaffPrincipal = Depends(require_staff)) -> StaffProfileResponse:
    return StaffProfileResponse(
        user_id=staff.user_id,
        name=staff.name,
        emp_no=staff.emp_no,
        role=staff.role.value,
        cities=list(staff.cities),
        stations=list(staff.stations),
        watermark_text=_watermark_for(staff.name, staff.emp_no),
    )


@router.post("/auth/candidate/session", response_model=CandidateSessionResponse)
async def create_candidate_session(body: CandidateSessionRequest, request: Request) -> CandidateSessionResponse:
    sid, tok, exp = issue_candidate_session_token(
        candidate_id=body.candidate_id,
        settings=request.app.state.settings,
    )
    return CandidateSessionResponse(
        session_id=sid,
        session_token=tok,
        candidate_id=body.candidate_id,
        expires_in=exp,
    )


@router.get("/staff/recruiters")
async def list_recruiters(
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict]:
    rows = list((await session.execute(select(Recruiter).order_by(Recruiter.emp_no.asc()))).scalars().all())
    return [
        {
            "id": r.id,
            "name": r.name,
            "emp_no": r.emp_no,
            "role": r.role,
            "city": r.city,
            "region": r.region,
            "station_id": r.station_id,
            "is_active": r.is_active,
            "assigned_count": r.assigned_count,
        }
        for r in rows
    ]
