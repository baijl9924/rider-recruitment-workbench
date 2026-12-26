"""Contract v1 Task 5 Privacy Vault Mock endpoints (tokenize / detokenize / mask / audit)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    CandidatePrincipal,
    StaffPrincipal,
    require_staff,
    require_staff_or_candidate,
)
from app.db.session import get_db_session
from app.schemas.contracts import (
    VaultAuditItem,
    VaultDetokenizeRequest,
    VaultDetokenizeResponse,
    VaultMaskResponse,
    VaultTokenizeRequest,
    VaultTokenizeResponse,
)

router = APIRouter(tags=["Vault Mock (Task 5 Contract v1)"])


@router.post("/vault/tokenize", response_model=VaultTokenizeResponse)
async def vault_tokenize_endpoint(
    body: VaultTokenizeRequest,
    request: Request,
    _principal: StaffPrincipal | CandidatePrincipal = Depends(require_staff_or_candidate),
    session: AsyncSession = Depends(get_db_session),
) -> VaultTokenizeResponse:
    res = await request.app.state.vault_client.tokenize(session, pii_type=body.type, value=body.value)
    await session.commit()
    return VaultTokenizeResponse(token=res.token, type=res.pii_type, masked=res.masked)


@router.post("/vault/detokenize", response_model=VaultDetokenizeResponse)
async def vault_detokenize_endpoint(
    body: VaultDetokenizeRequest,
    request: Request,
    staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> VaultDetokenizeResponse:
    res = await request.app.state.vault_client.detokenize(
        session,
        token=body.token,
        reason=body.reason,
        staff=staff,
    )
    await session.commit()
    return VaultDetokenizeResponse(
        token=res.token,
        type=res.pii_type,
        value=res.value,
        masked=res.masked,
        audit_id=res.audit_id,
    )


@router.get("/vault/mask/{token}", response_model=VaultMaskResponse)
async def vault_mask_endpoint(
    token: str,
    request: Request,
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> VaultMaskResponse:
    pii_type, masked = await request.app.state.vault_client.get_masked(session, token=token)
    return VaultMaskResponse(token=token, type=pii_type, masked=masked)


@router.get("/vault/audit", response_model=list[VaultAuditItem])
async def vault_audit_endpoint(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[VaultAuditItem]:
    rows = await request.app.state.vault_client.list_audits(session, limit=limit)
    return [
        VaultAuditItem(
            id=r.id,
            token=r.token,
            action=r.action,
            actor_id=r.actor_id,
            actor_name=r.actor_name,
            actor_emp_no=r.actor_emp_no,
            actor_role=r.actor_role,
            reason=r.reason,
            outcome=r.outcome,
            created_at=r.created_at,
        )
        for r in rows
    ]
