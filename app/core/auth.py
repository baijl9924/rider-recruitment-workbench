"""Staff Bearer JWT and Candidate Session Token authentication."""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Any

import jwt
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.core.errors import AppError

bearer_scheme = HTTPBearer(auto_error=False)


class StaffRole(str, Enum):
    RECRUITER = "recruiter"
    STATION_MANAGER = "station_manager"
    OPS = "ops"
    ADMIN = "admin"
    AUDITOR = "auditor"


@dataclass(frozen=True)
class StaffPrincipal:
    user_id: str
    name: str
    emp_no: str
    role: StaffRole
    cities: tuple[str, ...]
    stations: tuple[str, ...]


@dataclass(frozen=True)
class CandidatePrincipal:
    candidate_id: str
    session_id: str


# Built-in synthetic staff accounts for demo & local workbench login (100% fictional)
DEMO_STAFF_DIRECTORY: dict[str, dict[str, Any]] = {
    "recruiter_lin": {
        "user_id": "recruiter_lin",
        "name": "林招聘",
        "emp_no": "EMP-1001",
        "role": "recruiter",
        "cities": ["city_sh"],
        "stations": ["st_pudong_01", "st_xuhui_02", "st_minhang_03", "st_jingan_04"],
        "region": "浦东新区",
        "station_id": "st_pudong_01",
    },
    "recruiter_zhou": {
        "user_id": "recruiter_zhou",
        "name": "周专员",
        "emp_no": "EMP-1002",
        "role": "recruiter",
        "cities": ["city_sh"],
        "stations": ["st_xuhui_02", "st_jingan_04"],
        "region": "徐汇区",
        "station_id": "st_xuhui_02",
    },
    "recruiter_wu": {
        "user_id": "recruiter_wu",
        "name": "吴顾问",
        "emp_no": "EMP-1003",
        "role": "recruiter",
        "cities": ["city_sh"],
        "stations": ["st_minhang_03", "st_pudong_01"],
        "region": "闵行区",
        "station_id": "st_minhang_03",
    },
    "manager_chen": {
        "user_id": "manager_chen",
        "name": "陈站长",
        "emp_no": "EMP-2001",
        "role": "station_manager",
        "cities": ["city_sh"],
        "stations": ["st_pudong_01", "st_xuhui_02", "st_minhang_03", "st_jingan_04"],
        "region": "浦东新区",
        "station_id": "st_pudong_01",
    },
    "ops_zheng": {
        "user_id": "ops_zheng",
        "name": "郑运营",
        "emp_no": "EMP-3001",
        "role": "ops",
        "cities": ["city_sh"],
        "stations": ["st_pudong_01", "st_xuhui_02", "st_minhang_03", "st_jingan_04"],
        "region": "上海市",
        "station_id": None,
    },
    "auditor_sun": {
        "user_id": "auditor_sun",
        "name": "孙审计",
        "emp_no": "EMP-9001",
        "role": "auditor",
        "cities": ["city_sh"],
        "stations": [],
        "region": "上海市",
        "station_id": None,
    },
}


def issue_staff_token(
    *,
    user_id: str,
    role: str,
    name: str | None = None,
    emp_no: str | None = None,
    cities: list[str] | None = None,
    stations: list[str] | None = None,
    settings: Settings | None = None,
) -> tuple[str, int]:
    cfg = settings or get_settings()
    now = datetime.datetime.now(datetime.timezone.utc)
    exp = now + datetime.timedelta(seconds=cfg.jwt_expire_seconds)
    preset = DEMO_STAFF_DIRECTORY.get(user_id, {})
    payload = {
        "sub": user_id,
        "name": name or preset.get("name") or user_id,
        "emp_no": emp_no or preset.get("emp_no") or f"EMP-{user_id[-4:].upper()}",
        "role": role,
        "cities": cities if cities is not None else preset.get("cities", ["city_sh"]),
        "stations": stations if stations is not None else preset.get("stations", []),
        "type": "staff",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)
    return token, cfg.jwt_expire_seconds


def issue_candidate_session_token(
    *,
    candidate_id: str,
    session_id: str | None = None,
    settings: Settings | None = None,
) -> tuple[str, str, int]:
    cfg = settings or get_settings()
    sid = session_id or f"sess_{uuid.uuid4().hex[:16]}"
    now = datetime.datetime.now(datetime.timezone.utc)
    exp = now + datetime.timedelta(seconds=cfg.jwt_expire_seconds)
    payload = {
        "sub": candidate_id,
        "session_id": sid,
        "type": "candidate",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)
    return sid, token, cfg.jwt_expire_seconds


def decode_token(raw_token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    try:
        return jwt.decode(raw_token, cfg.jwt_secret, algorithms=[cfg.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "TOKEN_EXPIRED", "Authentication token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Invalid authentication token.") from exc


async def require_staff(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> StaffPrincipal:
    if creds is None or not creds.credentials:
        raise AppError(401, "UNAUTHORIZED", "Missing Bearer JWT token.")
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    payload = decode_token(creds.credentials, settings=settings)
    tok_type = payload.get("type") or payload.get("token_type") or payload.get("typ")
    if tok_type != "staff":
        raise AppError(403, "FORBIDDEN_TOKEN_TYPE", "Staff Bearer JWT required.")
    try:
        role = StaffRole(payload["role"])
    except (KeyError, ValueError) as exc:
        raise AppError(403, "INVALID_ROLE", "Unrecognized staff role in token.") from exc
    return StaffPrincipal(
        user_id=str(payload["sub"]),
        name=str(payload.get("name", payload["sub"])),
        emp_no=str(payload.get("emp_no", "EMP-0000")),
        role=role,
        cities=tuple(payload.get("cities", [])),
        stations=tuple(payload.get("stations", [])),
    )


async def require_staff_or_candidate(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    x_session_token: str | None = Header(default=None, alias="X-Session-Token"),
) -> StaffPrincipal | CandidatePrincipal:
    raw = (creds.credentials if creds and creds.credentials else None) or x_session_token
    if not raw:
        raise AppError(401, "UNAUTHORIZED", "Missing authentication token.")
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    payload = decode_token(raw, settings=settings)
    tok_type = payload.get("type") or payload.get("token_type") or payload.get("typ")
    if tok_type == "staff":
        return StaffPrincipal(
            user_id=str(payload["sub"]),
            name=str(payload.get("name", payload["sub"])),
            emp_no=str(payload.get("emp_no", "EMP-0000")),
            role=StaffRole(payload["role"]),
            cities=tuple(payload.get("cities", [])),
            stations=tuple(payload.get("stations", [])),
        )
    if tok_type in ("candidate", "candidate_session"):
        return CandidatePrincipal(
            candidate_id=str(payload["sub"]),
            session_id=str(payload.get("session_id") or payload.get("sid") or ""),
        )
    raise AppError(401, "INVALID_TOKEN", "Unknown token type.")


def require_write_staff(staff: StaffPrincipal = Depends(require_staff)) -> StaffPrincipal:
    if staff.role == StaffRole.AUDITOR:
        raise AppError(403, "FORBIDDEN_ROLE", "Auditor role is read-only and cannot modify records.")
    return staff
