"""Lead Pool, Routing Rules (by_station / by_region / round_robin), and CSV/XLSX/JSON Batch Import endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import StaffPrincipal, require_staff, require_write_staff
from app.core.errors import AppError
from app.db.models import RoutingRule, utcnow
from app.db.session import get_db_session
from app.schemas.contracts import (
    LeadBatchImportRequest,
    LeadImportSummaryResponse,
    LeadListResponse,
    RoutingRuleCreateRequest,
    RoutingRuleResponse,
    RoutingRuleUpdateRequest,
)
from app.services import lead_service

router = APIRouter(tags=["Leads & Routing"])


@router.get("/leads", response_model=LeadListResponse)
async def list_leads_endpoint(
    source_channel: str | None = Query(default=None),
    assigned_recruiter_id: str | None = Query(default=None),
    routing_strategy: str | None = Query(default=None),
    batch_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> LeadListResponse:
    items, total = await lead_service.list_leads(
        session,
        source_channel=source_channel,
        assigned_recruiter_id=assigned_recruiter_id,
        routing_strategy=routing_strategy,
        batch_id=batch_id,
        limit=limit,
    )
    return LeadListResponse(items=items, total=total)


@router.post("/leads/import-json", response_model=LeadImportSummaryResponse, status_code=201)
async def import_leads_json_endpoint(
    body: LeadBatchImportRequest,
    request: Request,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> LeadImportSummaryResponse:
    return await lead_service.import_leads_batch(
        session,
        items=body.leads,
        vault=request.app.state.vault_client,
        auto_create_candidate=body.auto_create_candidate,
    )


@router.post("/leads/import", response_model=LeadImportSummaryResponse, status_code=201)
async def import_leads_file_endpoint(
    request: Request,
    file: UploadFile = File(...),
    auto_create_candidate: bool = Form(default=True),
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> LeadImportSummaryResponse:
    filename = (file.filename or "").lower()
    raw = await file.read()
    if not raw:
        raise AppError(422, "EMPTY_FILE", "Uploaded lead import file is empty.")

    if filename.endswith(".csv"):
        items, invalid = lead_service.parse_csv_bytes(raw)
    elif filename.endswith(".xlsx"):
        items, invalid = lead_service.parse_xlsx_bytes(raw)
    else:
        raise AppError(422, "UNSUPPORTED_FILE_TYPE", "Only .csv and .xlsx files are supported.")

    return await lead_service.import_leads_batch(
        session,
        items=items,
        vault=request.app.state.vault_client,
        invalid_count=invalid,
        auto_create_candidate=auto_create_candidate,
    )


@router.post("/leads/import-demo", response_model=LeadImportSummaryResponse, status_code=201)
async def import_demo_100_leads_endpoint(
    request: Request,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> LeadImportSummaryResponse:
    """Import bundled 100 synthetic leads (80 unique + 20 duplicates) for instant AC #1 verification."""
    csv_path = Path(__file__).resolve().parents[2] / "data" / "synthetic_leads_100.csv"
    if not csv_path.exists():
        raise AppError(404, "DEMO_DATA_MISSING", "Bundled data/synthetic_leads_100.csv not found.")
    items, invalid = lead_service.parse_csv_bytes(csv_path.read_bytes())
    return await lead_service.import_leads_batch(
        session,
        items=items,
        vault=request.app.state.vault_client,
        invalid_count=invalid,
        auto_create_candidate=True,
    )


@router.get("/routing-rules", response_model=list[RoutingRuleResponse])
async def list_routing_rules_endpoint(
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[RoutingRuleResponse]:
    return await lead_service.list_routing_rules(session)


@router.post("/routing-rules", response_model=RoutingRuleResponse, status_code=201)
async def create_routing_rule_endpoint(
    body: RoutingRuleCreateRequest,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> RoutingRuleResponse:
    return await lead_service.create_routing_rule(
        session,
        name=body.name,
        strategy=body.strategy,
        priority=body.priority,
        station_id=body.station_id,
        region=body.region,
        recruiter_ids=body.recruiter_ids,
        is_active=body.is_active,
    )


@router.patch("/routing-rules/{rule_id}", response_model=RoutingRuleResponse)
async def update_routing_rule_endpoint(
    rule_id: str,
    body: RoutingRuleUpdateRequest,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> RoutingRuleResponse:
    rule = await session.get(RoutingRule, rule_id)
    if rule is None:
        raise AppError(404, "ROUTING_RULE_NOT_FOUND", f"Routing rule '{rule_id}' not found.")
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        rule.name = data["name"]
    if "priority" in data:
        rule.priority = data["priority"]
    if "station_id" in data:
        rule.station_id = data["station_id"]
    if "region" in data:
        rule.region = data["region"]
    if "recruiter_ids" in data and data["recruiter_ids"]:
        rule.recruiter_ids_json = json.dumps(data["recruiter_ids"], ensure_ascii=False)
    if "is_active" in data:
        rule.is_active = data["is_active"]
    rule.updated_at = utcnow()
    await session.commit()
    await session.refresh(rule)
    return lead_service._rule_to_response(rule)
