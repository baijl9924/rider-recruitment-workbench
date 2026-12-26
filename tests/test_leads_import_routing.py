"""AC #1: Batch import of 100 synthetic leads (CSV, XLSX, JSON), phone_token deduplication, and routing rules."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@pytest.mark.asyncio
async def test_import_100_synthetic_leads_csv_dedup_and_routing(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Import bundled 100-row CSV (80 unique + 20 dupes incl. formatted variants); verify exact dedup & routing rules."""
    csv_bytes = (DATA_DIR / "synthetic_leads_100.csv").read_bytes()
    resp = await client.post(
        "/api/v1/leads/import",
        headers=staff_headers,
        files={"file": ("synthetic_leads_100.csv", csv_bytes, "text/csv")},
        data={"auto_create_candidate": "true"},
    )
    assert resp.status_code == 201, resp.text
    summary = resp.json()
    assert summary["total_rows"] == 100
    assert summary["imported_count"] == 80
    assert summary["duplicate_count"] == 20
    assert summary["invalid_count"] == 0

    # All 3 routing strategies must have fired cleanly on the 80 unique leads
    # 20 Pudong target_station -> by_station, 20 Xuhui + 20 Minhang -> by_region, 20 Jingan -> round_robin
    breakdown = summary["strategy_breakdown"]
    assert breakdown.get("by_station") == 20
    assert breakdown.get("by_region") == 40
    assert breakdown.get("round_robin") == 20

    # Verify recruiter distribution happened across all 3 recruiters
    rec_breakdown = summary["recruiter_breakdown"]
    assert sum(rec_breakdown.values()) == 80
    assert set(rec_breakdown.keys()) == {"recruiter_lin", "recruiter_zhou", "recruiter_wu"}

    # Re-importing the exact same 100-row XLSX must report 0 new imports and 100 duplicates!
    xlsx_bytes = (DATA_DIR / "synthetic_leads_100.xlsx").read_bytes()
    resp2 = await client.post(
        "/api/v1/leads/import",
        headers=staff_headers,
        files={
            "file": (
                "synthetic_leads_100.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp2.status_code == 201
    summary2 = resp2.json()
    assert summary2["total_rows"] == 100
    assert summary2["imported_count"] == 0
    assert summary2["duplicate_count"] == 100


@pytest.mark.asyncio
async def test_import_100_synthetic_leads_xlsx_fresh_db(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Verify .xlsx Excel upload directly imports 80 unique and deduplicates 20 duplicates."""
    xlsx_bytes = (DATA_DIR / "synthetic_leads_100.xlsx").read_bytes()
    resp = await client.post(
        "/api/v1/leads/import",
        headers=staff_headers,
        files={
            "file": (
                "synthetic_leads_100.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp.status_code == 201, resp.text
    summary = resp.json()
    assert summary["total_rows"] == 100
    assert summary["imported_count"] == 80
    assert summary["duplicate_count"] == 20

    leads_resp = await client.get("/api/v1/leads", headers=staff_headers, params={"limit": 200})
    assert leads_resp.status_code == 200
    data = leads_resp.json()
    assert data["total"] == 80
    # Verify leads list always masks phone and exposes phone_token
    for item in data["items"][:10]:
        assert "****" in item["phone_masked"]
        assert item["phone_token"].startswith("tok_phone_")


@pytest.mark.asyncio
async def test_json_batch_import_and_custom_routing_rule(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Test JSON batch import API with custom high-priority by_station rule and cross-format phone dedup."""
    rule_resp = await client.post(
        "/api/v1/routing-rules",
        headers=staff_headers,
        json={
            "name": "高优测试站点规则",
            "strategy": "by_station",
            "priority": 1,
            "station_id": "st_jingan_04",
            "recruiter_ids": ["manager_chen"],
        },
    )
    assert rule_resp.status_code == 201

    resp = await client.post(
        "/api/v1/leads/import-json",
        headers=staff_headers,
        json={
            "auto_create_candidate": True,
            "leads": [
                {
                    "name": "陆测试",
                    "phone": "13600090001",
                    "source_channel": "api_partner",
                    "region": "静安区",
                    "target_station_id": "st_jingan_04",
                },
                {
                    "name": "陆测试重复格式",
                    "phone": "+86 136-0009-0001",
                    "source_channel": "api_partner",
                    "region": "静安区",
                    "target_station_id": "st_jingan_04",
                },
            ],
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["imported_count"] == 1
    assert body["duplicate_count"] == 1
    assert body["recruiter_breakdown"] == {"manager_chen": 1}
    assert body["strategy_breakdown"] == {"by_station": 1}
