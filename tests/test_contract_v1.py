"""AC #7: Shared Interface Contract v1 & OpenAPI 3.1 Compliance Tests."""

from __future__ import annotations

import httpx
import pytest


@pytest.mark.asyncio
async def test_openapi_31_and_api_v1_prefix_contract(client: httpx.AsyncClient) -> None:
    resp = await client.get("/openapi.json")
    assert resp.status_code == 200
    spec = resp.json()
    assert spec["openapi"].startswith("3.1")
    paths = set(spec["paths"].keys())

    required_paths = {
        "/healthz",
        "/api/v1/auth/staff/token",
        "/api/v1/auth/me",
        "/api/v1/auth/candidate/session",
        "/api/v1/candidates",
        "/api/v1/candidates/{candidate_id}",
        "/api/v1/candidates/{candidate_id}/transition",
        "/api/v1/candidates/{candidate_id}/reveal-phone",
        "/api/v1/leads",
        "/api/v1/leads/import",
        "/api/v1/leads/import-json",
        "/api/v1/routing-rules",
        "/api/v1/stations",
        "/api/v1/stations/recommend",
        "/api/v1/bookings",
        "/api/v1/bookings/{booking_id}/reschedule",
        "/api/v1/bookings/{booking_id}/cancel",
        "/api/v1/schedules",
        "/api/v1/webhooks/subscriptions",
        "/api/v1/webhooks/outbox",
        "/api/v1/webhooks/dispatch",
        "/api/v1/vault/tokenize",
        "/api/v1/vault/detokenize",
        "/api/v1/agent/sessions",
        "/api/v1/agent/sessions/{session_id}/messages",
    }
    missing = required_paths - paths
    assert not missing, f"Missing Contract v1 routes from OpenAPI spec: {missing}"


@pytest.mark.asyncio
async def test_unified_error_envelope_and_auth_guards(client: httpx.AsyncClient) -> None:
    """Unauthenticated request returns 401 {code, message}; 404 returns {code, message}; validation returns 422 {code, message}."""
    unauth = await client.get("/api/v1/candidates")
    assert unauth.status_code == 401
    assert set(unauth.json().keys()) == {"code", "message"}

    token_resp = await client.post("/api/v1/auth/staff/token", json={"user_id": "recruiter_lin", "role": "recruiter"})
    headers = {"Authorization": f"Bearer {token_resp.json()['access_token']}"}
    assert "林招聘 · EMP-1001 ·" in token_resp.json()["staff"]["watermark_text"]

    not_found = await client.get("/api/v1/candidates/non-existent-id", headers=headers)
    assert not_found.status_code == 404
    assert set(not_found.json().keys()) == {"code", "message"}

    bad_payload = await client.post("/api/v1/candidates", headers=headers, json={"birth_ym": "invalid-date"})
    assert bad_payload.status_code == 422
    assert set(bad_payload.json().keys()) == {"code", "message"}


@pytest.mark.asyncio
async def test_candidate_station_booking_contract_v1_fields(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Assert exact Contract v1 field sets on candidate, station, and booking responses."""
    c_list = (await client.get("/api/v1/candidates", headers=staff_headers)).json()["items"]
    c = c_list[0]
    required_candidate_fields = {
        "id",
        "name_token",
        "phone_token",
        "birth_ym",
        "area_text",
        "job_type",
        "has_ebike",
        "start_text",
        "experience_text",
        "health_cert",
        "source_channel",
        "station_id",
        "status",
        "consent_version",
        "consent_at",
        "retention_until",
        "created_at",
        "updated_at",
    }
    assert required_candidate_fields.issubset(set(c.keys()))

    stations = (await client.get("/api/v1/stations", headers=staff_headers)).json()
    assert {"id", "name", "lat", "lng", "open_quota"}.issubset(set(stations[0].keys()))

    bookings = (await client.get("/api/v1/bookings", headers=staff_headers)).json()
    assert {"id", "candidate_id", "station_id", "slot_start", "status"}.issubset(set(bookings[0].keys()))


@pytest.mark.asyncio
async def test_mock_vault_and_mock_agent_contract_v1(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Verify Task 5 Vault mock & Task 1 Agent mock conform strictly to Shared Contract v1."""
    # Task 5 Vault tokenize & detokenize
    t_phone = await client.post(
        "/api/v1/vault/tokenize",
        headers=staff_headers,
        json={"type": "phone", "value": "13800138000"},
    )
    assert t_phone.status_code == 200
    assert t_phone.json()["masked"] == "138****8000"
    tok = t_phone.json()["token"]

    t_name = await client.post(
        "/api/v1/vault/tokenize",
        headers=staff_headers,
        json={"type": "name", "value": "王骑手"},
    )
    assert t_name.status_code == 200
    assert t_name.json()["masked"] == "王**"

    d_resp = await client.post(
        "/api/v1/vault/detokenize",
        headers=staff_headers,
        json={"token": tok, "reason": "契约测试核验明文回查"},
    )
    assert d_resp.status_code == 200
    assert d_resp.json()["value"] == "13800138000"

    # Task 1 Agent sessions & messages
    s_resp = await client.post("/api/v1/agent/sessions", json={})
    assert s_resp.status_code == 201
    sid = s_resp.json()["session_id"]

    m_resp = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        json={"text": "我1995-06出生，想在浦东张江做全职专送，自带电动车，有健康证，明天上岗，干过2年外卖"},
    )
    assert m_resp.status_code == 200
    m = m_resp.json()
    assert {"reply", "quick_replies", "progress", "actions"}.issubset(set(m.keys()))
    assert m["progress"]["done"] == 7
    assert m["progress"]["total"] == 7
    assert "show_stations" in m["actions"]

    # Minor guard triggers end_minor action
    s_minor = (await client.post("/api/v1/agent/sessions", json={})).json()["session_id"]
    m_minor = (
        await client.post(
            f"/api/v1/agent/sessions/{s_minor}/messages",
            json={"text": "我2012-05出生，想报名骑手"},
        )
    ).json()
    assert "end_minor" in m_minor["actions"]
