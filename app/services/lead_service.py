"""Lead Pool, Routing Rules (by_station / by_region / round_robin), and CSV/XLSX/JSON Batch Import with phone_token dedup."""

from __future__ import annotations

import csv
import datetime
import io
import json
import uuid
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.eligibility import evaluate_eligibility
from app.core.errors import AppError
from app.db.models import Candidate, Lead, Recruiter, RoutingRule, Station, utcnow
from app.schemas.contracts import (
    LeadCreateItem,
    LeadImportSummaryResponse,
    LeadResponse,
    RoutingRuleResponse,
)
from app.services.outbox_service import enqueue_outbox_event
from app.services.vault_client import VaultClient

HEADER_ALIASES: dict[str, str] = {
    "name": "name",
    "姓名": "name",
    "候选人姓名": "name",
    "phone": "phone",
    "手机号": "phone",
    "联系电话": "phone",
    "source_channel": "source_channel",
    "来源": "source_channel",
    "来源渠道": "source_channel",
    "渠道": "source_channel",
    "city": "city",
    "城市": "city",
    "region": "region",
    "区域": "region",
    "行政区": "region",
    "area_text": "area_text",
    "街道": "area_text",
    "意向区域": "area_text",
    "target_station_id": "target_station_id",
    "station_id": "target_station_id",
    "意向站点": "target_station_id",
    "站点ID": "target_station_id",
    "birth_ym": "birth_ym",
    "出生年月": "birth_ym",
    "job_type": "job_type",
    "工种": "job_type",
    "has_ebike": "has_ebike",
    "电动车": "has_ebike",
    "health_cert": "health_cert",
    "健康证": "health_cert",
    "start_text": "start_text",
    "到岗时间": "start_text",
    "experience_text": "experience_text",
    "配送经验": "experience_text",
    "note": "note",
    "备注": "note",
}


def _parse_bool(raw: Any) -> bool | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        return raw
    s = str(raw).strip().lower()
    if s in ("true", "1", "yes", "y", "是", "有"):
        return True
    if s in ("false", "0", "no", "n", "否", "无"):
        return False
    return None


def _normalize_row(raw_row: dict[str, Any]) -> LeadCreateItem | None:
    mapped: dict[str, Any] = {}
    for k, v in raw_row.items():
        if k is None:
            continue
        key = HEADER_ALIASES.get(str(k).strip().lower()) or HEADER_ALIASES.get(str(k).strip())
        if key:
            mapped[key] = "" if v is None else str(v).strip()

    name = mapped.get("name", "")
    phone = mapped.get("phone", "")
    if not name or not phone or len(phone) < 6:
        return None

    job_type = mapped.get("job_type", "undecided") or "undecided"
    if job_type not in ("fulltime", "parttime", "undecided"):
        job_type = "fulltime" if "全" in job_type else ("parttime" if "兼" in job_type else "undecided")

    health_cert = mapped.get("health_cert", "unknown") or "unknown"
    if health_cert not in ("none", "holding", "processing", "unknown"):
        if "持" in health_cert or "有" in health_cert:
            health_cert = "holding"
        elif "办" in health_cert:
            health_cert = "processing"
        elif "无" in health_cert:
            health_cert = "none"
        else:
            health_cert = "unknown"

    birth_ym = mapped.get("birth_ym") or None
    if birth_ym and len(birth_ym) != 7:
        birth_ym = None

    return LeadCreateItem(
        name=name,
        phone=phone,
        source_channel=mapped.get("source_channel") or "channel_import",
        city=mapped.get("city") or "上海市",
        region=mapped.get("region") or "",
        area_text=mapped.get("area_text") or "",
        target_station_id=mapped.get("target_station_id") or None,
        birth_ym=birth_ym,
        job_type=job_type,  # type: ignore[arg-type]
        has_ebike=_parse_bool(mapped.get("has_ebike")),
        health_cert=health_cert,  # type: ignore[arg-type]
        start_text=mapped.get("start_text") or None,
        experience_text=mapped.get("experience_text") or None,
        note=mapped.get("note") or "",
    )


def parse_csv_bytes(content: bytes) -> tuple[list[LeadCreateItem], int]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    items: list[LeadCreateItem] = []
    invalid = 0
    for row in reader:
        if not any(v and str(v).strip() for v in row.values()):
            continue
        parsed = _normalize_row(row)
        if parsed is None:
            invalid += 1
        else:
            items.append(parsed)
    return items, invalid


def parse_xlsx_bytes(content: bytes) -> tuple[list[LeadCreateItem], int]:
    wb = load_workbook(filename=io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        return [], 0
    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    items: list[LeadCreateItem] = []
    invalid = 0
    for values in rows[1:]:
        if not any(v is not None and str(v).strip() != "" for v in values):
            continue
        raw_row = {headers[i]: values[i] if i < len(values) else None for i in range(len(headers))}
        parsed = _normalize_row(raw_row)
        if parsed is None:
            invalid += 1
        else:
            items.append(parsed)
    return items, invalid


def _rule_to_response(rule: RoutingRule) -> RoutingRuleResponse:
    try:
        rec_ids = json.loads(rule.recruiter_ids_json)
    except json.JSONDecodeError:
        rec_ids = []
    return RoutingRuleResponse(
        id=rule.id,
        name=rule.name,
        strategy=rule.strategy,  # type: ignore[arg-type]
        priority=rule.priority,
        station_id=rule.station_id,
        region=rule.region,
        recruiter_ids=rec_ids,
        cursor_index=rule.cursor_index,
        is_active=rule.is_active,
        created_at=rule.created_at,
    )


async def _assign_recruiter_by_rules(
    session: AsyncSession,
    *,
    target_station_id: str | None,
    region: str,
    area_text: str,
    active_rules: list[RoutingRule],
    recruiters_by_id: dict[str, Recruiter],
) -> tuple[str | None, str | None, str]:
    """Evaluate active routing rules in priority order (by_station -> by_region -> round_robin)."""
    matched_rule: RoutingRule | None = None

    for rule in active_rules:
        rec_ids = [r for r in json.loads(rule.recruiter_ids_json) if r in recruiters_by_id]
        if not rec_ids:
            continue
        if rule.strategy == "by_station" and target_station_id and rule.station_id == target_station_id:
            matched_rule = rule
            break
        if rule.strategy == "by_region" and rule.region:
            if rule.region == region or (area_text and rule.region in area_text):
                matched_rule = rule
                break
        if rule.strategy == "round_robin":
            matched_rule = rule
            break

    if matched_rule is None:
        # Fallback to first active recruiter
        all_recs = list(recruiters_by_id.values())
        if not all_recs:
            return None, None, "unassigned"
        chosen = min(all_recs, key=lambda r: r.assigned_count)
        chosen.assigned_count += 1
        return chosen.id, None, "round_robin"

    rec_ids = [r for r in json.loads(matched_rule.recruiter_ids_json) if r in recruiters_by_id]
    idx = matched_rule.cursor_index % len(rec_ids)
    chosen_id = rec_ids[idx]
    matched_rule.cursor_index += 1
    recruiters_by_id[chosen_id].assigned_count += 1
    return chosen_id, matched_rule.id, matched_rule.strategy


async def import_leads_batch(
    session: AsyncSession,
    *,
    items: list[LeadCreateItem],
    vault: VaultClient,
    invalid_count: int = 0,
    auto_create_candidate: bool = True,
) -> LeadImportSummaryResponse:
    """Import a batch of leads with Vault phone_token deduplication and routing rule assignment."""
    batch_id = f"batch_{uuid.uuid4().hex[:12]}"

    # Pre-load existing phone_tokens, stations, recruiters, and priority-sorted active rules
    existing_lead_tokens = set((await session.execute(select(Lead.phone_token))).scalars().all())
    existing_cand_tokens = set((await session.execute(select(Candidate.phone_token))).scalars().all())
    seen_tokens = existing_lead_tokens | existing_cand_tokens

    valid_station_ids = set((await session.execute(select(Station.id))).scalars().all())
    recruiters = list((await session.execute(select(Recruiter).where(Recruiter.is_active.is_(True)))).scalars().all())
    recruiters_by_id = {r.id: r for r in recruiters}
    active_rules = list(
        (
            await session.execute(
                select(RoutingRule)
                .where(RoutingRule.is_active.is_(True))
                .order_by(RoutingRule.priority.asc(), RoutingRule.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    imported_count = 0
    duplicate_count = 0
    duplicate_tokens: list[str] = []
    strategy_breakdown: dict[str, int] = {}
    recruiter_breakdown: dict[str, int] = {}

    now = utcnow()
    for item in items:
        phone_res = await vault.tokenize(session, pii_type="phone", value=item.phone)
        if phone_res.token in seen_tokens:
            duplicate_count += 1
            duplicate_tokens.append(phone_res.token)
            continue

        seen_tokens.add(phone_res.token)
        name_res = await vault.tokenize(session, pii_type="name", value=item.name)

        station_id = item.target_station_id if item.target_station_id in valid_station_ids else None
        recruiter_id, rule_id, strategy = await _assign_recruiter_by_rules(
            session,
            target_station_id=station_id,
            region=item.region,
            area_text=item.area_text,
            active_rules=active_rules,
            recruiters_by_id=recruiters_by_id,
        )

        candidate_id: str | None = None
        if auto_create_candidate:
            _, intent_score = evaluate_eligibility(
                birth_ym=item.birth_ym,
                has_ebike=item.has_ebike,
                health_cert=item.health_cert,
                area_text=item.area_text or item.region,
                job_type=item.job_type,
                start_text=item.start_text,
                experience_text=item.experience_text,
            )
            cand = Candidate(
                name_token=name_res.token,
                phone_token=phone_res.token,
                name_masked=name_res.masked,
                phone_masked=phone_res.masked,
                birth_ym=item.birth_ym,
                area_text=item.area_text or item.region or None,
                job_type=item.job_type,
                has_ebike=item.has_ebike,
                start_text=item.start_text,
                experience_text=item.experience_text,
                health_cert=item.health_cert,
                source_channel=item.source_channel,
                city=item.city,
                station_id=station_id,
                status="new",
                consent_version="v1.0",
                consent_at=now,
                retention_until=now + datetime.timedelta(days=90),
                assigned_recruiter_id=recruiter_id,
                intent_score=intent_score,
                ai_summary=f"渠道导入线索（{item.source_channel}），已按 {strategy} 规则分配给招聘专员跟进。",
            )
            session.add(cand)
            await session.flush()
            candidate_id = cand.id
            await enqueue_outbox_event(
                session,
                event_type="candidate.created",
                aggregate_type="candidate",
                aggregate_id=cand.id,
                payload={
                    "candidate_id": cand.id,
                    "phone_token": cand.phone_token,
                    "source_channel": cand.source_channel,
                    "assigned_recruiter_id": recruiter_id,
                    "routing_strategy": strategy,
                    "import_batch_id": batch_id,
                },
            )

        lead = Lead(
            name_token=name_res.token,
            phone_token=phone_res.token,
            name_masked=name_res.masked,
            phone_masked=phone_res.masked,
            source_channel=item.source_channel,
            city=item.city,
            region=item.region,
            area_text=item.area_text,
            target_station_id=station_id,
            assigned_recruiter_id=recruiter_id,
            routing_rule_id=rule_id,
            routing_strategy=strategy,
            candidate_id=candidate_id,
            status="converted" if candidate_id else "assigned",
            import_batch_id=batch_id,
            raw_note=item.note,
        )
        session.add(lead)

        imported_count += 1
        strategy_breakdown[strategy] = strategy_breakdown.get(strategy, 0) + 1
        if recruiter_id:
            recruiter_breakdown[recruiter_id] = recruiter_breakdown.get(recruiter_id, 0) + 1

    await session.commit()
    return LeadImportSummaryResponse(
        batch_id=batch_id,
        total_rows=len(items) + invalid_count,
        imported_count=imported_count,
        duplicate_count=duplicate_count,
        invalid_count=invalid_count,
        strategy_breakdown=strategy_breakdown,
        recruiter_breakdown=recruiter_breakdown,
        duplicate_phone_tokens=duplicate_tokens[:50],
    )


async def list_leads(
    session: AsyncSession,
    *,
    source_channel: str | None = None,
    assigned_recruiter_id: str | None = None,
    routing_strategy: str | None = None,
    batch_id: str | None = None,
    limit: int = 100,
) -> tuple[list[LeadResponse], int]:
    stmt = select(Lead)
    count_stmt = select(func.count(Lead.id))
    if source_channel:
        stmt = stmt.where(Lead.source_channel == source_channel)
        count_stmt = count_stmt.where(Lead.source_channel == source_channel)
    if assigned_recruiter_id:
        stmt = stmt.where(Lead.assigned_recruiter_id == assigned_recruiter_id)
        count_stmt = count_stmt.where(Lead.assigned_recruiter_id == assigned_recruiter_id)
    if routing_strategy:
        stmt = stmt.where(Lead.routing_strategy == routing_strategy)
        count_stmt = count_stmt.where(Lead.routing_strategy == routing_strategy)
    if batch_id:
        stmt = stmt.where(Lead.import_batch_id == batch_id)
        count_stmt = count_stmt.where(Lead.import_batch_id == batch_id)

    total = int((await session.execute(count_stmt)).scalar_one() or 0)
    rows = list((await session.execute(stmt.order_by(Lead.created_at.desc()).limit(limit))).scalars().all())
    st_map = {r[0]: r[1] for r in (await session.execute(select(Station.id, Station.name))).all()}
    rec_map = {r[0]: r[1] for r in (await session.execute(select(Recruiter.id, Recruiter.name))).all()}
    return (
        [
            LeadResponse(
                id=l.id,
                name_token=l.name_token,
                phone_token=l.phone_token,
                name_masked=l.name_masked,
                phone_masked=l.phone_masked,
                source_channel=l.source_channel,
                city=l.city,
                region=l.region,
                area_text=l.area_text,
                target_station_id=l.target_station_id,
                target_station_name=st_map.get(l.target_station_id or ""),
                assigned_recruiter_id=l.assigned_recruiter_id,
                assigned_recruiter_name=rec_map.get(l.assigned_recruiter_id or ""),
                routing_rule_id=l.routing_rule_id,
                routing_strategy=l.routing_strategy,
                candidate_id=l.candidate_id,
                status=l.status,
                import_batch_id=l.import_batch_id,
                raw_note=l.raw_note,
                created_at=l.created_at,
            )
            for l in rows
        ],
        total,
    )


async def list_routing_rules(session: AsyncSession) -> list[RoutingRuleResponse]:
    rows = list(
        (await session.execute(select(RoutingRule).order_by(RoutingRule.priority.asc(), RoutingRule.created_at.asc())))
        .scalars()
        .all()
    )
    return [_rule_to_response(r) for r in rows]


async def create_routing_rule(
    session: AsyncSession,
    *,
    name: str,
    strategy: str,
    priority: int,
    station_id: str | None,
    region: str | None,
    recruiter_ids: list[str],
    is_active: bool,
) -> RoutingRuleResponse:
    if strategy == "by_station" and not station_id:
        raise AppError(422, "STATION_ID_REQUIRED", "Strategy 'by_station' requires 'station_id'.")
    if strategy == "by_region" and not region:
        raise AppError(422, "REGION_REQUIRED", "Strategy 'by_region' requires 'region'.")

    rule = RoutingRule(
        name=name,
        strategy=strategy,
        priority=priority,
        station_id=station_id,
        region=region,
        recruiter_ids_json=json.dumps(recruiter_ids, ensure_ascii=False),
        is_active=is_active,
    )
    session.add(rule)
    await session.commit()
    await session.refresh(rule)
    return _rule_to_response(rule)
