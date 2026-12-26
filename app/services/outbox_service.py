"""Transactional Outbox + HMAC-SHA256 Webhook Dispatcher with retry and idempotency."""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import OutboxEvent, WebhookDelivery, WebhookSubscription, utcnow


def compute_hmac_signature(secret: str, timestamp: str, raw_body: bytes) -> str:
    """Compute Contract v1 HMAC-SHA256 webhook signature over '<timestamp>.<body>'."""
    message = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_hmac_signature(secret: str, timestamp: str, raw_body: bytes, received_sig: str) -> bool:
    expected = compute_hmac_signature(secret, timestamp, raw_body)
    return hmac.compare_digest(expected, received_sig.strip())


async def enqueue_outbox_event(
    session: AsyncSession,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    payload: dict[str, Any],
    idempotency_key: str | None = None,
    max_attempts: int = 5,
) -> OutboxEvent:
    """Insert an OutboxEvent inside the caller's active DB transaction (atomic outbox)."""
    idem = idempotency_key or f"evt:{event_type}:{aggregate_id}:{uuid.uuid4().hex[:12]}"
    existing_stmt = select(OutboxEvent).where(OutboxEvent.idempotency_key == idem)
    existing = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        return existing

    event_payload = {
        "event_type": event_type,
        "aggregate_type": aggregate_type,
        "aggregate_id": aggregate_id,
        "idempotency_key": idem,
        "occurred_at": utcnow().isoformat(),
        "data": payload,
    }
    evt = OutboxEvent(
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        idempotency_key=idem,
        payload_json=json.dumps(event_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
        status="pending",
        attempt_count=0,
        max_attempts=max_attempts,
        next_retry_at=utcnow(),
    )
    session.add(evt)
    await session.flush()
    return evt


def _ensure_utc(dt: datetime.datetime | None) -> datetime.datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def _subscription_matches(sub: WebhookSubscription, event_type: str) -> bool:
    try:
        types = json.loads(sub.event_types_json)
    except json.JSONDecodeError:
        types = ["*"]
    return "*" in types or event_type in types


@dataclass
class DispatchSummary:
    processed_events: int = 0
    delivered_count: int = 0
    retried_count: int = 0
    dead_letter_count: int = 0
    skipped_count: int = 0


async def dispatch_pending_events(
    session: AsyncSession,
    *,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    now: datetime.datetime | None = None,
    force_retry: bool = False,
    limit: int = 100,
) -> DispatchSummary:
    """Dispatch pending/retrying Outbox events to active Webhook subscriptions with HMAC signing & backoff."""
    ref_now = _ensure_utc(now) or utcnow()
    summary = DispatchSummary()

    subs_res = await session.execute(select(WebhookSubscription).where(WebhookSubscription.is_active.is_(True)))
    active_subs = list(subs_res.scalars().all())

    stmt = (
        select(OutboxEvent)
        .where(OutboxEvent.status.in_(["pending", "retrying"]))
        .order_by(OutboxEvent.created_at.asc())
        .limit(limit)
    )
    events = list((await session.execute(stmt)).scalars().all())

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=settings.webhook_timeout_seconds)

    try:
        for evt in events:
            next_retry = _ensure_utc(evt.next_retry_at)
            if not force_retry and next_retry is not None and next_retry > ref_now:
                summary.skipped_count += 1
                continue

            matching_subs = [s for s in active_subs if _subscription_matches(s, evt.event_type)]
            if not matching_subs:
                summary.skipped_count += 1
                continue

            summary.processed_events += 1
            evt.attempt_count += 1
            raw_body = evt.payload_json.encode("utf-8")
            ts_str = str(int(ref_now.timestamp()))

            all_succeeded = True
            last_err: str | None = None

            for sub in matching_subs:
                # Skip subscription if this exact event was already delivered successfully to this subscription
                prev_ok = (
                    await session.execute(
                        select(WebhookDelivery).where(
                            WebhookDelivery.event_id == evt.id,
                            WebhookDelivery.subscription_id == sub.id,
                            WebhookDelivery.success.is_(True),
                        )
                    )
                ).scalar_one_or_none()
                if prev_ok is not None:
                    continue

                sig = compute_hmac_signature(sub.secret, ts_str, raw_body)
                headers = {
                    "Content-Type": "application/json",
                    "X-Webhook-Signature": sig,
                    "X-Signature-256": sig,
                    "X-Webhook-Timestamp": ts_str,
                    "X-Event-Id": evt.id,
                    "X-Event-Type": evt.event_type,
                    "X-Idempotency-Key": evt.idempotency_key,
                    "X-Delivery-Attempt": str(evt.attempt_count),
                }
                status_code: int | None = None
                ok = False
                err_msg: str | None = None
                try:
                    resp = await client.post(sub.url, content=raw_body, headers=headers)
                    status_code = resp.status_code
                    if 200 <= resp.status_code < 300:
                        ok = True
                    else:
                        err_msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
                except Exception as exc:  # noqa: BLE001
                    err_msg = f"{type(exc).__name__}: {exc}"

                session.add(
                    WebhookDelivery(
                        event_id=evt.id,
                        subscription_id=sub.id,
                        idempotency_key=evt.idempotency_key,
                        attempt=evt.attempt_count,
                        status_code=status_code,
                        success=ok,
                        signature=sig,
                        error_message=err_msg,
                    )
                )
                if not ok:
                    all_succeeded = False
                    last_err = err_msg

            if all_succeeded:
                evt.status = "delivered"
                evt.delivered_at = ref_now
                evt.last_error = None
                evt.next_retry_at = None
                summary.delivered_count += 1
            else:
                evt.last_error = last_err
                if evt.attempt_count >= evt.max_attempts:
                    evt.status = "dead_letter"
                    evt.next_retry_at = None
                    summary.dead_letter_count += 1
                else:
                    backoff = settings.webhook_base_backoff_seconds * (2 ** (evt.attempt_count - 1))
                    evt.status = "retrying"
                    evt.next_retry_at = ref_now + datetime.timedelta(seconds=backoff)
                    summary.retried_count += 1

        await session.commit()
    finally:
        if owns_client:
            await client.aclose()

    return summary


class MockWebhookReceiverStore:
    """In-memory idempotent webhook consumer for local demos and contract tests."""

    def __init__(self) -> None:
        self.processed_keys: set[str] = set()
        self.received_events: list[dict[str, Any]] = []
        self.duplicate_hits: int = 0

    def reset(self) -> None:
        self.processed_keys.clear()
        self.received_events.clear()
        self.duplicate_hits = 0

    def record(self, *, idempotency_key: str, event_id: str, event_type: str, payload: dict[str, Any]) -> bool:
        """Return True if newly processed, False if duplicate idempotency_key was ignored."""
        if idempotency_key in self.processed_keys:
            self.duplicate_hits += 1
            return False
        self.processed_keys.add(idempotency_key)
        self.received_events.append(
            {
                "idempotency_key": idempotency_key,
                "event_id": event_id,
                "event_type": event_type,
                "payload": payload,
                "received_at": utcnow().isoformat(),
            }
        )
        return True
