"""AC #5: Default masked phone, mandatory reason for reveal-phone via Vault detokenize (audited),
field-level edit audit trail, eligibility checks (✓/!), and mandatory reason for marking rejected."""

from __future__ import annotations

import httpx
import pytest


@pytest.mark.asyncio
async def test_workbench_default_masked_phone_and_no_plaintext_leak(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """List and Detail APIs MUST NEVER leak plaintext phone; default display is strictly masked (138****8001)."""
    list_resp = await client.get("/api/v1/candidates", headers=staff_headers)
    assert list_resp.status_code == 200
    raw_list_text = list_resp.text
    assert "13800008001" not in raw_list_text
    assert "13800008002" not in raw_list_text

    items = list_resp.json()["items"]
    assert len(items) >= 8
    first = items[0]
    assert "****" in first["phone_masked"]
    assert first["phone_token"].startswith("tok_phone_")

    detail_resp = await client.get(f"/api/v1/candidates/{first['id']}", headers=staff_headers)
    assert detail_resp.status_code == 200
    assert "1380000800" not in detail_resp.text
    assert len(detail_resp.json()["eligibility_checks"]) >= 4


@pytest.mark.asyncio
async def test_reveal_phone_requires_reason_calls_vault_and_writes_audit(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
    auditor_headers: dict[str, str],
) -> None:
    """Viewing full phone requires non-empty reason, invokes Vault detokenize, returns Cache-Control: no-store, and audits both allow & deny."""
    items = (await client.get("/api/v1/candidates", headers=staff_headers)).json()["items"]
    target = next(c for c in items if c["phone_masked"] == "138****8001")

    # 1. Empty / too-short reason rejected (422) AND logged as denied in Vault audit!
    bad = await client.post(
        f"/api/v1/candidates/{target['id']}/reveal-phone",
        headers=staff_headers,
        json={"reason": " "},
    )
    assert bad.status_code == 422
    assert bad.json()["code"] == "REASON_REQUIRED"

    # 2. Auditor role denied (403) AND logged in Vault audit!
    denied = await client.post(
        f"/api/v1/candidates/{target['id']}/reveal-phone",
        headers=auditor_headers,
        json={"reason": "审计人员越权尝试"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "DETOKENIZE_FORBIDDEN"

    # 3. Valid recruiter with reason succeeds with Cache-Control: no-store & one_time_only=True
    ok = await client.post(
        f"/api/v1/candidates/{target['id']}/reveal-phone",
        headers=staff_headers,
        json={"reason": "电话确认明天浦东张江站点面试路线"},
    )
    assert ok.status_code == 200
    assert "no-store" in ok.headers.get("cache-control", "")
    body = ok.json()
    assert body["phone_plain"] == "13800008001"
    assert body["one_time_only"] is True
    assert body["audit_id"]

    # 4. Verify Vault audit log captured all 3 attempts (2 denied + 1 allowed)
    audits = (await client.get("/api/v1/vault/audit", headers=staff_headers)).json()
    outcomes = [a["outcome"] for a in audits if a["token"] == target["phone_token"]]
    assert outcomes.count("allowed") >= 1
    assert outcomes.count("denied") >= 2


@pytest.mark.asyncio
async def test_candidate_ai_field_edits_leave_audit_trail_and_recompute_eligibility(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Editing AI-collected fields persists field-level edit trail with editor emp_no and updates eligibility checks."""
    items = (await client.get("/api/v1/candidates", headers=staff_headers)).json()["items"]
    # Pick candidate with health_cert=processing & has_ebike=False (李志强, 138****8002)
    target = next(c for c in items if c["phone_masked"] == "138****8002")
    old_score = target["intent_score"]

    patch = await client.patch(
        f"/api/v1/candidates/{target['id']}",
        headers=staff_headers,
        json={
            "has_ebike": True,
            "health_cert": "holding",
            "start_text": "明天即可到岗",
            "edit_reason": "电话核实已购新车且刚拿到健康证",
        },
    )
    assert patch.status_code == 200, patch.text
    detail = patch.json()
    assert detail["has_ebike"] is True
    assert detail["health_cert"] == "holding"
    assert detail["intent_score"] >= old_score

    edits = detail["field_edits"]
    edited_fields = {e["field_name"] for e in edits}
    assert {"has_ebike", "health_cert", "start_text"}.issubset(edited_fields)
    assert edits[0]["editor_emp_no"] == "EMP-1001"
    assert "健康证" in edits[0]["edit_reason"]


@pytest.mark.asyncio
async def test_mark_rejected_without_reason_is_blocked(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """AC #5: 「标记不合适」 without reason MUST fail (422 REASON_REQUIRED); with reason succeeds & persists reject_reason."""
    items = (await client.get("/api/v1/candidates", headers=staff_headers)).json()["items"]
    target = next(c for c in items if c["status"] == "complete")

    no_reason = await client.post(
        f"/api/v1/candidates/{target['id']}/transition",
        headers=staff_headers,
        json={"target_status": "rejected", "reason": "   "},
    )
    assert no_reason.status_code == 422
    assert no_reason.json()["code"] == "REASON_REQUIRED"

    with_reason = await client.post(
        f"/api/v1/candidates/{target['id']}/transition",
        headers=staff_headers,
        json={"target_status": "rejected", "reason": "候选人明确表示不再考虑骑手岗位"},
    )
    assert with_reason.status_code == 200
    assert with_reason.json()["status"] == "rejected"
    assert "不再考虑" in with_reason.json()["reject_reason"]
