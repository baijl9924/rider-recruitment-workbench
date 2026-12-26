"""AC #4: Transactional Outbox events on every state transition, HMAC-SHA256 signing, retry backoff, and idempotent delivery."""

from __future__ import annotations

import datetime
import json

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from app.services.outbox_service import (
    compute_hmac_signature,
    dispatch_pending_events,
    verify_hmac_signature,
)


@pytest.mark.asyncio
async def test_every_lifecycle_mutation_emits_corresponding_outbox_event(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Verify candidate.created, candidate.updated, candidate.completed, booking.created, booking.cancelled, handoff.requested."""
    c_resp = await client.post(
        "/api/v1/candidates",
        headers=staff_headers,
        json={
            "name": "事件测试骑手",
            "phone": "13300040001",
            "birth_ym": "1995-03",
            "area_text": "浦东张江",
            "station_id": "st_pudong_01",
            "status": "new",
        },
    )
    assert c_resp.status_code == 201
    cid = c_resp.json()["id"]

    # new -> collecting (candidate.updated) -> complete (candidate.completed)
    await client.post(f"/api/v1/candidates/{cid}/transition", headers=staff_headers, json={"target_status": "collecting"})
    await client.post(f"/api/v1/candidates/{cid}/transition", headers=staff_headers, json={"target_status": "complete"})

    # Book (booking.created + candidate.updated) -> Cancel (booking.cancelled + candidate.updated)
    slot = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).replace(
        hour=15, minute=0, second=0, microsecond=0
    )
    b = await client.post(
        "/api/v1/bookings",
        headers=staff_headers,
        json={"candidate_id": cid, "station_id": "st_pudong_01", "slot_start": slot.isoformat()},
    )
    assert b.status_code == 201
    bid = b.json()["id"]

    await client.post(f"/api/v1/bookings/{bid}/cancel", headers=staff_headers, json={"reason": "改期测试"})

    # complete -> handoff (handoff.requested)
    await client.post(
        f"/api/v1/candidates/{cid}/transition",
        headers=staff_headers,
        json={"target_status": "handoff", "reason": "咨询补贴政策"},
    )

    outbox = (await client.get("/api/v1/webhooks/outbox", headers=staff_headers, params={"limit": 200})).json()
    related = [e for e in outbox if e["aggregate_id"] in (cid, bid)]
    emitted_types = {e["event_type"] for e in related}

    expected_all_6 = {
        "candidate.created",
        "candidate.updated",
        "candidate.completed",
        "booking.created",
        "booking.cancelled",
        "handoff.requested",
    }
    assert expected_all_6.issubset(emitted_types), f"Missing events: {expected_all_6 - emitted_types}"


@pytest.mark.asyncio
async def test_webhook_hmac_signature_retry_backoff_and_idempotency(test_settings: Settings) -> None:
    """Test HMAC-SHA256 verification, exponential backoff retry on 503 then 200 recovery, and idempotent duplicate delivery."""
    app = create_app(settings_override=test_settings)
    secret = test_settings.webhook_default_secret

    received_headers: list[dict[str, str]] = []
    received_keys: set[str] = set()
    unique_processed = 0
    call_count = 0

    def mock_transport_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count, unique_processed
        call_count += 1
        sig = request.headers.get("X-Signature-256", "")
        ts = request.headers.get("X-Webhook-Timestamp", "")
        idem = request.headers.get("X-Idempotency-Key", "")
        assert verify_hmac_signature(secret, ts, request.content, sig), "HMAC signature mismatch!"

        # Fail first attempt for the first event to verify retry backoff!
        if call_count == 1:
            return httpx.Response(503, text="Upstream temporarily unavailable")

        received_headers.append(dict(request.headers))
        if idem not in received_keys:
            received_keys.add(idem)
            unique_processed += 1
            return httpx.Response(200, json={"accepted": True, "duplicate": False})
        return httpx.Response(200, json={"accepted": True, "duplicate": True})

    async with app.router.lifespan_context(app):
        async with app.state.session_factory() as session:
            from app.db.models import WebhookSubscription
            from app.services.outbox_service import enqueue_outbox_event

            # Clear seeded events for focused assertion
            from sqlalchemy import delete
            from app.db.models import OutboxEvent

            await session.execute(delete(OutboxEvent))
            sub = WebhookSubscription(
                name="Test Receiver",
                url="https://receiver.example.test/webhook",
                secret=secret,
                event_types_json='["*"]',
                is_active=True,
            )
            session.add(sub)
            evt = await enqueue_outbox_event(
                session,
                event_type="handoff.requested",
                aggregate_type="candidate",
                aggregate_id="cand_test_01",
                payload={"candidate_id": "cand_test_01", "reason": "人工咨询"},
                idempotency_key="evt:handoff:cand_test_01:v1",
                max_attempts=3,
            )
            # Duplicate enqueue with identical idempotency_key must deduplicate cleanly
            evt_dup = await enqueue_outbox_event(
                session,
                event_type="handoff.requested",
                aggregate_type="candidate",
                aggregate_id="cand_test_01",
                payload={"candidate_id": "cand_test_01", "reason": "人工咨询"},
                idempotency_key="evt:handoff:cand_test_01:v1",
                max_attempts=3,
            )
            assert evt.id == evt_dup.id
            await session.commit()

            mock_http = httpx.AsyncClient(transport=httpx.MockTransport(mock_transport_handler))
            try:
                t0 = datetime.datetime.now(datetime.timezone.utc)
                # Attempt 1 -> receiver returns 503 -> status becomes 'retrying', next_retry_at = t0 + 2s
                res1 = await dispatch_pending_events(session, settings=test_settings, http_client=mock_http, now=t0)
                assert res1.processed_events == 1
                assert res1.retried_count == 1
                assert res1.delivered_count == 0

                # Before backoff window expires (t0 + 1s), dispatcher skips it
                res_early = await dispatch_pending_events(
                    session,
                    settings=test_settings,
                    http_client=mock_http,
                    now=t0 + datetime.timedelta(seconds=1),
                )
                assert res_early.skipped_count == 1
                assert res_early.processed_events == 0

                # After backoff window (t0 + 3s), attempt 2 succeeds -> status becomes 'delivered'
                res2 = await dispatch_pending_events(
                    session,
                    settings=test_settings,
                    http_client=mock_http,
                    now=t0 + datetime.timedelta(seconds=3),
                )
                assert res2.processed_events == 1
                assert res2.delivered_count == 1
                assert unique_processed == 1
            finally:
                await mock_http.aclose()


@pytest.mark.asyncio
async def test_mock_receiver_hmac_validation_and_duplicate_idempotency(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    """Verify built-in /webhooks/mock-receiver rejects invalid HMAC (401) and deduplicates replayed idempotency_key."""
    body = json.dumps({"event_type": "booking.created", "idempotency_key": "evt:idem:replay-001"}).encode("utf-8")
    ts = "1766700000"
    valid_sig = compute_hmac_signature(test_settings.webhook_default_secret, ts, body)

    # Invalid signature rejected
    bad = await client.post(
        "/api/v1/webhooks/mock-receiver",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature-256": "sha256=0000000000000000",
            "X-Webhook-Timestamp": ts,
            "X-Idempotency-Key": "evt:idem:replay-001",
        },
    )
    assert bad.status_code == 401
    assert bad.json()["code"] == "INVALID_WEBHOOK_SIGNATURE"

    # First delivery accepted as new
    ok1 = await client.post(
        "/api/v1/webhooks/mock-receiver",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature-256": valid_sig,
            "X-Webhook-Timestamp": ts,
            "X-Idempotency-Key": "evt:idem:replay-001",
        },
    )
    assert ok1.status_code == 200
    assert ok1.json()["duplicate"] is False
    assert ok1.json()["total_unique_received"] == 1

    # Replay with exact same idempotency_key returns 200 with duplicate=True and does NOT double-count!
    ok2 = await client.post(
        "/api/v1/webhooks/mock-receiver",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Signature-256": valid_sig,
            "X-Webhook-Timestamp": ts,
            "X-Idempotency-Key": "evt:idem:replay-001",
        },
    )
    assert ok2.status_code == 200
    assert ok2.json()["duplicate"] is True
    assert ok2.json()["total_unique_received"] == 1
    assert ok2.json()["duplicate_hits"] == 1
