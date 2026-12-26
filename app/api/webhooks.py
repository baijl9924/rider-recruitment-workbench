"""Transactional Outbox, HMAC-SHA256 Webhook Dispatcher, and built-in Idempotent Mock Receiver."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import StaffPrincipal, require_staff, require_write_staff
from app.core.errors import AppError
from app.db.models import OutboxEvent, WebhookSubscription
from app.db.session import get_db_session
from app.schemas.contracts import (
    OutboxEventResponse,
    WebhookDispatchResultResponse,
    WebhookSubscriptionCreateRequest,
    WebhookSubscriptionResponse,
)
from app.services.outbox_service import dispatch_pending_events, verify_hmac_signature

router = APIRouter(tags=["Outbox & Webhooks"])


@router.get("/webhooks/subscriptions", response_model=list[WebhookSubscriptionResponse])
async def list_subscriptions(
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[WebhookSubscriptionResponse]:
    rows = list((await session.execute(select(WebhookSubscription).order_by(WebhookSubscription.created_at.desc()))).scalars().all())
    return [
        WebhookSubscriptionResponse(
            id=s.id,
            name=s.name,
            url=s.url,
            event_types=json.loads(s.event_types_json or '["*"]'),
            is_active=s.is_active,
            created_at=s.created_at,
        )
        for s in rows
    ]


@router.post("/webhooks/subscriptions", response_model=WebhookSubscriptionResponse, status_code=201)
async def create_subscription(
    body: WebhookSubscriptionCreateRequest,
    request: Request,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> WebhookSubscriptionResponse:
    secret = body.secret or request.app.state.settings.webhook_default_secret
    sub = WebhookSubscription(
        name=body.name,
        url=body.url,
        secret=secret,
        event_types_json=json.dumps(body.event_types, ensure_ascii=False),
        is_active=body.is_active,
    )
    session.add(sub)
    await session.commit()
    await session.refresh(sub)
    return WebhookSubscriptionResponse(
        id=sub.id,
        name=sub.name,
        url=sub.url,
        event_types=body.event_types,
        is_active=sub.is_active,
        created_at=sub.created_at,
    )


@router.delete("/webhooks/subscriptions/{sub_id}", status_code=204)
async def delete_subscription(
    sub_id: str,
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    sub = await session.get(WebhookSubscription, sub_id)
    if sub is None:
        raise AppError(404, "SUBSCRIPTION_NOT_FOUND", f"Webhook subscription '{sub_id}' not found.")
    await session.delete(sub)
    await session.commit()


@router.get("/webhooks/outbox", response_model=list[OutboxEventResponse])
async def list_outbox_events(
    event_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _staff: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db_session),
) -> list[OutboxEventResponse]:
    stmt = select(OutboxEvent)
    if event_type:
        stmt = stmt.where(OutboxEvent.event_type == event_type)
    if status:
        stmt = stmt.where(OutboxEvent.status == status)
    rows = list((await session.execute(stmt.order_by(OutboxEvent.created_at.desc()).limit(limit))).scalars().all())
    return [
        OutboxEventResponse(
            id=e.id,
            event_type=e.event_type,
            aggregate_type=e.aggregate_type,
            aggregate_id=e.aggregate_id,
            idempotency_key=e.idempotency_key,
            payload=json.loads(e.payload_json),
            status=e.status,
            attempt_count=e.attempt_count,
            max_attempts=e.max_attempts,
            next_retry_at=e.next_retry_at,
            last_error=e.last_error,
            delivered_at=e.delivered_at,
            created_at=e.created_at,
        )
        for e in rows
    ]


@router.post("/webhooks/dispatch", response_model=WebhookDispatchResultResponse)
async def dispatch_outbox_endpoint(
    request: Request,
    force_retry: bool = Query(default=False),
    _staff: StaffPrincipal = Depends(require_write_staff),
    session: AsyncSession = Depends(get_db_session),
) -> WebhookDispatchResultResponse:
    summary = await dispatch_pending_events(
        session,
        settings=request.app.state.settings,
        force_retry=force_retry,
    )
    return WebhookDispatchResultResponse(
        processed_events=summary.processed_events,
        delivered_count=summary.delivered_count,
        retried_count=summary.retried_count,
        dead_letter_count=summary.dead_letter_count,
        skipped_count=summary.skipped_count,
    )


@router.post("/webhooks/mock-receiver")
async def mock_webhook_receiver(
    request: Request,
    x_webhook_signature: str | None = Header(default=None),
    x_signature_256: str | None = Header(default=None),
    x_webhook_timestamp: str | None = Header(default=None),
    x_event_id: str | None = Header(default=None),
    x_event_type: str | None = Header(default=None),
    x_idempotency_key: str | None = Header(default=None),
) -> dict:
    """Built-in idempotent HMAC-SHA256 webhook consumer for local verification."""
    raw_body = await request.body()
    sig = x_webhook_signature or x_signature_256 or ""
    ts = x_webhook_timestamp or ""
    secret = request.app.state.settings.webhook_default_secret

    if not verify_hmac_signature(secret, ts, raw_body, sig):
        raise AppError(401, "INVALID_WEBHOOK_SIGNATURE", "HMAC-SHA256 webhook signature verification failed.")

    payload = json.loads(raw_body.decode("utf-8"))
    idem = x_idempotency_key or payload.get("idempotency_key") or x_event_id or "unknown"
    store = request.app.state.mock_webhook_store
    is_new = store.record(
        idempotency_key=idem,
        event_id=x_event_id or "",
        event_type=x_event_type or payload.get("event_type", ""),
        payload=payload,
    )
    return {
        "accepted": True,
        "duplicate": not is_new,
        "idempotency_key": idem,
        "total_unique_received": len(store.received_events),
        "duplicate_hits": store.duplicate_hits,
    }


@router.get("/webhooks/mock-receiver/events")
async def list_mock_receiver_events(
    request: Request,
    _staff: StaffPrincipal = Depends(require_staff),
) -> dict:
    store = request.app.state.mock_webhook_store
    return {
        "total_unique_received": len(store.received_events),
        "duplicate_hits": store.duplicate_hits,
        "events": store.received_events[-50:],
    }
