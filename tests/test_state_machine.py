"""AC #2: Exhaustive Candidate State Machine tests covering ALL 8x8 = 64 state pairs (unit + HTTP API)."""

from __future__ import annotations

import httpx
import pytest

from app.core.errors import AppError
from app.core.state_machine import (
    ALL_CANDIDATE_STATES,
    ALLOWED_TRANSITIONS,
    is_transition_allowed,
    validate_transition,
)

ALL_64_PAIRS = [(src, dst) for src in ALL_CANDIDATE_STATES for dst in ALL_CANDIDATE_STATES]


@pytest.mark.parametrize(("src", "dst"), ALL_64_PAIRS)
def test_state_machine_all_64_pairs_unit(src: str, dst: str) -> None:
    """Every single (src, dst) pair across all 8 contract states must match ALLOWED_TRANSITIONS."""
    expected_legal = dst in ALLOWED_TRANSITIONS[src]
    assert is_transition_allowed(src, dst) is expected_legal

    if expected_legal:
        reason = "不符合岗位条件" if dst == "rejected" else None
        human_confirmed = dst == "hired"
        # Must NOT raise
        validate_transition(src, dst, reason=reason, human_confirmed=human_confirmed)
    else:
        with pytest.raises(AppError) as exc_info:
            validate_transition(src, dst, reason="test reason", human_confirmed=True)
        assert exc_info.value.status_code == 409
        assert exc_info.value.code == "INVALID_STATE_TRANSITION"


def test_state_machine_pair_counts() -> None:
    assert len(ALL_CANDIDATE_STATES) == 8
    assert len(ALL_64_PAIRS) == 64
    legal_count = sum(1 for s, d in ALL_64_PAIRS if is_transition_allowed(s, d))
    illegal_count = sum(1 for s, d in ALL_64_PAIRS if not is_transition_allowed(s, d))
    assert legal_count == 21
    assert illegal_count == 43


def test_rejected_requires_non_empty_reason() -> None:
    for bad_reason in (None, "", "   "):
        with pytest.raises(AppError) as exc_info:
            validate_transition("complete", "rejected", reason=bad_reason)
        assert exc_info.value.status_code == 422
        assert exc_info.value.code == "REASON_REQUIRED"


def test_hired_requires_human_confirmation() -> None:
    with pytest.raises(AppError) as exc_info:
        validate_transition("interviewed", "hired", human_confirmed=False)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "HUMAN_CONFIRMATION_REQUIRED"


@pytest.mark.asyncio
async def test_state_machine_full_happy_path_and_illegal_api(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Verify full lifecycle new -> collecting -> complete -> booked -> interviewed -> hired via API,
    plus 409 rejection of skipped/terminal transitions and unified {code, message} error shape."""
    create_resp = await client.post(
        "/api/v1/candidates",
        headers=staff_headers,
        json={
            "name": "测试骑手甲",
            "phone": "13700020001",
            "birth_ym": "1996-05",
            "area_text": "浦东新区张江镇",
            "job_type": "fulltime",
            "has_ebike": True,
            "health_cert": "holding",
            "station_id": "st_pudong_01",
            "status": "new",
        },
    )
    assert create_resp.status_code == 201
    cid = create_resp.json()["id"]

    # Illegal skip: new -> booked must be rejected with 409 {code, message}
    bad = await client.post(
        f"/api/v1/candidates/{cid}/transition",
        headers=staff_headers,
        json={"target_status": "booked"},
    )
    assert bad.status_code == 409
    assert bad.json()["code"] == "INVALID_STATE_TRANSITION"
    assert "message" in bad.json()

    # Legal chain: new -> collecting -> complete -> booked -> interviewed -> hired
    for step_status, extra in [
        ("collecting", {}),
        ("complete", {}),
        ("booked", {}),
        ("interviewed", {}),
    ]:
        r = await client.post(
            f"/api/v1/candidates/{cid}/transition",
            headers=staff_headers,
            json={"target_status": step_status, **extra},
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == step_status

    # Hiring without human_confirmed=True must fail with 422
    unconfirmed = await client.post(
        f"/api/v1/candidates/{cid}/transition",
        headers=staff_headers,
        json={"target_status": "hired", "human_confirmed": False},
    )
    assert unconfirmed.status_code == 422
    assert unconfirmed.json()["code"] == "HUMAN_CONFIRMATION_REQUIRED"

    # Confirmed hire succeeds
    hired = await client.post(
        f"/api/v1/candidates/{cid}/transition",
        headers=staff_headers,
        json={"target_status": "hired", "human_confirmed": True},
    )
    assert hired.status_code == 200
    assert hired.json()["status"] == "hired"

    # Terminal state hired -> ANY state must fail with 409
    for dst in ALL_CANDIDATE_STATES:
        r = await client.post(
            f"/api/v1/candidates/{cid}/transition",
            headers=staff_headers,
            json={"target_status": dst, "reason": "test", "human_confirmed": True},
        )
        assert r.status_code == 409
        assert r.json()["code"] == "INVALID_STATE_TRANSITION"
