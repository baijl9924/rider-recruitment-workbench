"""Candidate domain service: CRUD, field-level edit audit trail, strict state machine, and Vault detokenize."""

from __future__ import annotations

import datetime
import json
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import StaffPrincipal
from app.core.eligibility import evaluate_eligibility
from app.core.errors import AppError
from app.core.state_machine import (
    ALLOWED_TRANSITIONS,
    event_type_for_status,
    validate_transition,
)
from app.db.models import (
    Booking,
    Candidate,
    CandidateFieldEdit,
    Recruiter,
    Station,
    utcnow,
)
from app.schemas.contracts import (
    BookingResponse,
    CandidateCreateRequest,
    CandidateDetailResponse,
    CandidateFieldEditItem,
    CandidateResponse,
    CandidateTransitionRequest,
    CandidateUpdateRequest,
    EligibilityCheckItem,
    RevealPhoneResponse,
)
from app.services.outbox_service import enqueue_outbox_event
from app.services.vault_client import VaultClient

EDITABLE_FIELDS = (
    "birth_ym",
    "area_text",
    "job_type",
    "has_ebike",
    "start_text",
    "experience_text",
    "health_cert",
    "station_id",
    "assigned_recruiter_id",
    "ai_summary",
)


def _safe_json_list(raw: str) -> list[dict[str, str]]:
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def build_candidate_response(
    cand: Candidate,
    *,
    station_names: dict[str, str] | None = None,
    recruiter_names: dict[str, str] | None = None,
) -> CandidateResponse:
    checks, _ = evaluate_eligibility(
        birth_ym=cand.birth_ym,
        has_ebike=cand.has_ebike,
        health_cert=cand.health_cert,
        area_text=cand.area_text,
        job_type=cand.job_type,
        start_text=cand.start_text,
        experience_text=cand.experience_text,
    )
    allowed = sorted(ALLOWED_TRANSITIONS.get(cand.status, frozenset()))
    return CandidateResponse(
        id=cand.id,
        name_token=cand.name_token,
        phone_token=cand.phone_token,
        birth_ym=cand.birth_ym,
        area_text=cand.area_text,
        job_type=cand.job_type,  # type: ignore[arg-type]
        has_ebike=cand.has_ebike,
        start_text=cand.start_text,
        experience_text=cand.experience_text,
        health_cert=cand.health_cert,  # type: ignore[arg-type]
        source_channel=cand.source_channel,
        station_id=cand.station_id,
        status=cand.status,  # type: ignore[arg-type]
        consent_version=cand.consent_version,
        consent_at=cand.consent_at,
        retention_until=cand.retention_until,
        created_at=cand.created_at,
        updated_at=cand.updated_at,
        name_masked=cand.name_masked,
        phone_masked=cand.phone_masked,
        city=cand.city,
        station_name=(station_names or {}).get(cand.station_id or ""),
        assigned_recruiter_id=cand.assigned_recruiter_id,
        assigned_recruiter_name=(recruiter_names or {}).get(cand.assigned_recruiter_id or ""),
        intent_score=cand.intent_score,
        ai_summary=cand.ai_summary,
        dialog_highlights=_safe_json_list(cand.dialog_highlights_json),
        eligibility_checks=[EligibilityCheckItem(**c) for c in checks],
        allowed_transitions=allowed,  # type: ignore[arg-type]
        reject_reason=cand.reject_reason,
        handoff_reason=cand.handoff_reason,
        hired_confirmed_by=cand.hired_confirmed_by,
    )


async def _load_lookup_maps(session: AsyncSession) -> tuple[dict[str, str], dict[str, str]]:
    st_rows = (await session.execute(select(Station.id, Station.name))).all()
    rec_rows = (await session.execute(select(Recruiter.id, Recruiter.name))).all()
    return {r[0]: r[1] for r in st_rows}, {r[0]: r[1] for r in rec_rows}


async def create_candidate(
    session: AsyncSession,
    *,
    req: CandidateCreateRequest,
    vault: VaultClient,
    commit: bool = True,
) -> CandidateResponse:
    if req.name:
        name_res = await vault.tokenize(session, pii_type="name", value=req.name)
        name_token, name_masked = name_res.token, name_res.masked
    elif req.name_token:
        name_token = req.name_token
        try:
            _, name_masked = await vault.get_masked(session, token=name_token)
        except AppError:
            name_masked = "候**"
    else:
        raise AppError(422, "NAME_REQUIRED", "Either 'name' or 'name_token' must be provided.")

    if req.phone:
        phone_res = await vault.tokenize(session, pii_type="phone", value=req.phone)
        phone_token, phone_masked = phone_res.token, phone_res.masked
    elif req.phone_token:
        phone_token = req.phone_token
        try:
            _, phone_masked = await vault.get_masked(session, token=phone_token)
        except AppError:
            phone_masked = "138****0000"
    else:
        raise AppError(422, "PHONE_REQUIRED", "Either 'phone' or 'phone_token' must be provided.")

    if req.id:
        existing_by_id = await session.get(Candidate, req.id)
        if existing_by_id is not None:
            st_map, rec_map = await _load_lookup_maps(session)
            return build_candidate_response(existing_by_id, station_names=st_map, recruiter_names=rec_map)

    if not phone_token.startswith("pending_"):
        dup = (await session.execute(select(Candidate).where(Candidate.phone_token == phone_token))).scalar_one_or_none()
        if dup is not None:
            raise AppError(409, "DUPLICATE_CANDIDATE", f"Candidate with phone_token '{phone_token}' already exists.")

    if req.station_id:
        st = await session.get(Station, req.station_id)
        if st is None:
            raise AppError(404, "STATION_NOT_FOUND", f"Station '{req.station_id}' not found.")

    _, intent_score = evaluate_eligibility(
        birth_ym=req.birth_ym,
        has_ebike=req.has_ebike,
        health_cert=req.health_cert,
        area_text=req.area_text,
        job_type=req.job_type,
        start_text=req.start_text,
        experience_text=req.experience_text,
    )

    now = utcnow()
    cand_kwargs: dict[str, Any] = {
        "name_token": name_token,
        "phone_token": phone_token,
        "name_masked": name_masked,
        "phone_masked": phone_masked,
        "birth_ym": req.birth_ym,
        "area_text": req.area_text,
        "job_type": req.job_type,
        "has_ebike": req.has_ebike,
        "start_text": req.start_text,
        "experience_text": req.experience_text,
        "health_cert": req.health_cert,
        "source_channel": req.source_channel,
        "city": req.city,
        "station_id": req.station_id,
        "status": req.status,
        "consent_version": req.consent_version,
        "consent_at": req.consent_at or now,
        "retention_until": req.retention_until or (now + datetime.timedelta(days=90)),
        "assigned_recruiter_id": req.assigned_recruiter_id,
        "intent_score": intent_score,
        "ai_summary": req.ai_summary or _default_summary(req),
        "dialog_highlights_json": json.dumps(req.dialog_highlights, ensure_ascii=False),
    }
    if req.id:
        cand_kwargs["id"] = req.id
    cand = Candidate(**cand_kwargs)
    session.add(cand)
    await session.flush()

    await enqueue_outbox_event(
        session,
        event_type="candidate.created",
        aggregate_type="candidate",
        aggregate_id=cand.id,
        payload={
            "candidate_id": cand.id,
            "phone_token": cand.phone_token,
            "status": cand.status,
            "station_id": cand.station_id,
            "source_channel": cand.source_channel,
        },
    )

    if commit:
        await session.commit()
        await session.refresh(cand)

    st_map, rec_map = await _load_lookup_maps(session)
    return build_candidate_response(cand, station_names=st_map, recruiter_names=rec_map)


def _default_summary(req: CandidateCreateRequest) -> str:
    parts = []
    if req.area_text:
        parts.append(f"意向区域：{req.area_text}")
    if req.job_type != "undecided":
        parts.append(f"求职类型：{'全职专送' if req.job_type == 'fulltime' else '兼职众包'}")
    if req.has_ebike is not None:
        parts.append("自备电动车" if req.has_ebike else "需站点协助租车")
    if req.start_text:
        parts.append(f"到岗：{req.start_text}")
    if not parts:
        return "AI 招聘助手已建档，等待补充完整 7 项求职信息。"
    return "AI 建档摘要：" + "；".join(parts) + "。"


async def list_candidates(
    session: AsyncSession,
    *,
    q: str | None = None,
    status: str | None = None,
    source_channel: str | None = None,
    station_id: str | None = None,
    assigned_recruiter_id: str | None = None,
    min_intent_score: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[CandidateResponse], int]:
    stmt = select(Candidate)
    count_stmt = select(func.count(Candidate.id))

    filters: list[Any] = []
    if status:
        filters.append(Candidate.status == status)
    if source_channel:
        filters.append(Candidate.source_channel == source_channel)
    if station_id:
        filters.append(Candidate.station_id == station_id)
    if assigned_recruiter_id:
        filters.append(Candidate.assigned_recruiter_id == assigned_recruiter_id)
    if min_intent_score is not None:
        filters.append(Candidate.intent_score >= min_intent_score)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        filters.append(
            or_(
                Candidate.name_masked.ilike(kw),
                Candidate.phone_masked.ilike(kw),
                Candidate.area_text.ilike(kw),
                Candidate.id.ilike(kw),
                Candidate.ai_summary.ilike(kw),
            )
        )

    for flt in filters:
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)

    total = int((await session.execute(count_stmt)).scalar_one() or 0)
    stmt = stmt.order_by(Candidate.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = list((await session.execute(stmt)).scalars().all())
    st_map, rec_map = await _load_lookup_maps(session)
    return [build_candidate_response(c, station_names=st_map, recruiter_names=rec_map) for c in rows], total


async def get_candidate_detail(session: AsyncSession, *, candidate_id: str) -> CandidateDetailResponse:
    cand = await session.get(Candidate, candidate_id)
    if cand is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", f"Candidate '{candidate_id}' not found.")
    st_map, rec_map = await _load_lookup_maps(session)
    base = build_candidate_response(cand, station_names=st_map, recruiter_names=rec_map)

    edits_rows = list(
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
    bookings_rows = list(
        (
            await session.execute(
                select(Booking).where(Booking.candidate_id == candidate_id).order_by(Booking.slot_start.desc())
            )
        )
        .scalars()
        .all()
    )
    booking_items = [
        BookingResponse(
            id=b.id,
            candidate_id=b.candidate_id,
            station_id=b.station_id,
            slot_start=b.slot_start,
            slot_end=b.slot_end,
            status=b.status,  # type: ignore[arg-type]
            notes=b.notes,
            created_by=b.created_by,
            candidate_name_masked=cand.name_masked,
            candidate_phone_masked=cand.phone_masked,
            station_name=st_map.get(b.station_id),
            created_at=b.created_at,
            updated_at=b.updated_at,
        )
        for b in bookings_rows
    ]
    return CandidateDetailResponse(
        **base.model_dump(),
        field_edits=[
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
            for e in edits_rows
        ],
        bookings=booking_items,
    )


async def update_candidate_fields(
    session: AsyncSession,
    *,
    candidate_id: str,
    req: CandidateUpdateRequest,
    staff: StaffPrincipal,
) -> CandidateDetailResponse:
    cand = await session.get(Candidate, candidate_id)
    if cand is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", f"Candidate '{candidate_id}' not found.")

    update_data = req.model_dump(exclude_unset=True)
    edit_reason = str(update_data.pop("edit_reason", req.edit_reason) or "").strip()

    if "station_id" in update_data and update_data["station_id"]:
        st = await session.get(Station, update_data["station_id"])
        if st is None:
            raise AppError(404, "STATION_NOT_FOUND", f"Station '{update_data['station_id']}' not found.")

    changed_fields: dict[str, dict[str, Any]] = {}
    for field in EDITABLE_FIELDS:
        if field not in update_data:
            continue
        new_val = update_data[field]
        old_val = getattr(cand, field)
        if old_val != new_val:
            setattr(cand, field, new_val)
            session.add(
                CandidateFieldEdit(
                    candidate_id=cand.id,
                    field_name=field,
                    old_value=None if old_val is None else str(old_val),
                    new_value=None if new_val is None else str(new_val),
                    editor_id=staff.user_id,
                    editor_name=staff.name,
                    editor_emp_no=staff.emp_no,
                    edit_reason=edit_reason,
                )
            )
            changed_fields[field] = {"old": old_val, "new": new_val}

    if changed_fields:
        _, new_score = evaluate_eligibility(
            birth_ym=cand.birth_ym,
            has_ebike=cand.has_ebike,
            health_cert=cand.health_cert,
            area_text=cand.area_text,
            job_type=cand.job_type,
            start_text=cand.start_text,
            experience_text=cand.experience_text,
        )
        cand.intent_score = new_score
        cand.updated_at = utcnow()
        await enqueue_outbox_event(
            session,
            event_type="candidate.updated",
            aggregate_type="candidate",
            aggregate_id=cand.id,
            payload={
                "candidate_id": cand.id,
                "changed_fields": changed_fields,
                "editor_id": staff.user_id,
                "edit_reason": edit_reason,
            },
        )
        await session.commit()

    return await get_candidate_detail(session, candidate_id=candidate_id)


async def transition_candidate_status(
    session: AsyncSession,
    *,
    candidate_id: str,
    req: CandidateTransitionRequest,
    staff: StaffPrincipal,
) -> CandidateResponse:
    cand = await session.get(Candidate, candidate_id)
    if cand is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", f"Candidate '{candidate_id}' not found.")

    previous_status = cand.status
    validate_transition(
        previous_status,
        req.target_status,
        reason=req.reason,
        human_confirmed=req.human_confirmed,
    )

    cand.status = req.target_status
    cand.updated_at = utcnow()
    if req.target_status == "rejected":
        cand.reject_reason = (req.reason or "").strip()
    elif req.target_status == "handoff":
        cand.handoff_reason = (req.reason or "专员主动转人工跟进").strip()
    elif req.target_status == "hired":
        cand.hired_confirmed_by = f"{staff.name} ({staff.emp_no})"

    session.add(
        CandidateFieldEdit(
            candidate_id=cand.id,
            field_name="status",
            old_value=previous_status,
            new_value=req.target_status,
            editor_id=staff.user_id,
            editor_name=staff.name,
            editor_emp_no=staff.emp_no,
            edit_reason=(req.reason or f"状态流转 {previous_status} -> {req.target_status}").strip(),
        )
    )

    evt_type = event_type_for_status(req.target_status)
    await enqueue_outbox_event(
        session,
        event_type=evt_type,
        aggregate_type="candidate",
        aggregate_id=cand.id,
        payload={
            "candidate_id": cand.id,
            "from_status": previous_status,
            "to_status": req.target_status,
            "reason": (req.reason or "").strip(),
            "operator_id": staff.user_id,
            "operator_emp_no": staff.emp_no,
            "human_confirmed": req.human_confirmed,
        },
    )

    await session.commit()
    await session.refresh(cand)
    st_map, rec_map = await _load_lookup_maps(session)
    return build_candidate_response(cand, station_names=st_map, recruiter_names=rec_map)


async def reveal_candidate_phone(
    session: AsyncSession,
    *,
    candidate_id: str,
    reason: str,
    staff: StaffPrincipal,
    vault: VaultClient,
    approval_id: str | None = None,
    caller_bearer_token: str | None = None,
) -> RevealPhoneResponse:
    cand = await session.get(Candidate, candidate_id)
    if cand is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", f"Candidate '{candidate_id}' not found.")

    detok = await vault.detokenize(
        session,
        token=cand.phone_token,
        reason=reason,
        staff=staff,
        approval_id=approval_id,
        caller_bearer_token=caller_bearer_token,
    )
    await session.commit()
    return RevealPhoneResponse(
        candidate_id=cand.id,
        phone_token=cand.phone_token,
        phone_plain=detok.value,
        phone_masked=detok.masked,
        audit_id=detok.audit_id,
        one_time_only=True,
        cache_control="no-store",
    )
