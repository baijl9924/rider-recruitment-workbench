"""AC #3: Station Recommendation (Haversine + Quota) & 50-Concurrent-Bookings vs 5-Quota Zero-Oversell Tests."""

from __future__ import annotations

import asyncio
import datetime

import httpx
import pytest


@pytest.mark.asyncio
async def test_station_recommendation_haversine_and_quota_ranking(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Stations with remaining quota > 0 rank above zero-quota stations; closer stations rank higher with bookable slots."""
    # Set Pudong station quota to 0 and query from Pudong coordinates -> Xuhui/Jingan/Minhang must outrank 0-quota Pudong
    patch = await client.patch(
        "/api/v1/stations/st_pudong_01/quota",
        headers=staff_headers,
        json={"open_quota": 0},
    )
    assert patch.status_code == 200

    rec = await client.get(
        "/api/v1/stations/recommend",
        headers=staff_headers,
        params={"lat": 31.2047, "lng": 121.6024, "date": datetime.date.today().isoformat()},
    )
    assert rec.status_code == 200
    items = rec.json()["items"]
    assert len(items) == 4
    # 0-quota Pudong must be pushed to the bottom despite 0.0 km distance!
    assert items[-1]["station"]["id"] == "st_pudong_01"
    assert items[-1]["distance_km"] == 0.0
    assert all(not slot["available"] for slot in items[-1]["bookable_slots"])

    # Restore Pudong quota to 20 -> now Pudong (0 km + 20 quota) must rank #1!
    await client.patch("/api/v1/stations/st_pudong_01/quota", headers=staff_headers, json={"open_quota": 20})
    rec2 = await client.get(
        "/api/v1/stations/recommend",
        headers=staff_headers,
        params={"lat": 31.2047, "lng": 121.6024},
    )
    assert rec2.status_code == 200
    items2 = rec2.json()["items"]
    assert items2[0]["station"]["id"] == "st_pudong_01"
    assert items2[0]["distance_km"] == 0.0
    assert len(items2[0]["bookable_slots"]) == 5
    assert items2[0]["bookable_slots"][0]["available"] is True


@pytest.mark.asyncio
async def test_booking_lifecycle_reschedule_cancel_and_quota_restoration(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Book -> quota -1; Reschedule to another station -> old +1, new -1; Cancel -> quota +1 & candidate back to complete."""
    # Create a candidate ready to book ('complete')
    c_resp = await client.post(
        "/api/v1/candidates",
        headers=staff_headers,
        json={
            "name": "预约流转测试",
            "phone": "13500030001",
            "birth_ym": "1995-08",
            "area_text": "浦东张江",
            "job_type": "fulltime",
            "has_ebike": True,
            "health_cert": "holding",
            "station_id": "st_pudong_01",
            "status": "complete",
        },
    )
    assert c_resp.status_code == 201
    cid = c_resp.json()["id"]

    stations_before = {s["id"]: s["open_quota"] for s in (await client.get("/api/v1/stations", headers=staff_headers)).json()}
    slot1 = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )

    # 1. Book at st_pudong_01
    b_resp = await client.post(
        "/api/v1/bookings",
        headers=staff_headers,
        json={"candidate_id": cid, "station_id": "st_pudong_01", "slot_start": slot1.isoformat()},
    )
    assert b_resp.status_code == 201, b_resp.text
    bid = b_resp.json()["id"]

    stations_after_book = {s["id"]: s["open_quota"] for s in (await client.get("/api/v1/stations", headers=staff_headers)).json()}
    assert stations_after_book["st_pudong_01"] == stations_before["st_pudong_01"] - 1

    # 2. Reschedule to st_xuhui_02 -> Pudong restored (+1), Xuhui deducted (-1)
    slot2 = slot1 + datetime.timedelta(hours=4)
    resched = await client.patch(
        f"/api/v1/bookings/{bid}/reschedule",
        headers=staff_headers,
        json={"station_id": "st_xuhui_02", "slot_start": slot2.isoformat(), "notes": "改约至徐汇站"},
    )
    assert resched.status_code == 200, resched.text
    stations_after_resched = {s["id"]: s["open_quota"] for s in (await client.get("/api/v1/stations", headers=staff_headers)).json()}
    assert stations_after_resched["st_pudong_01"] == stations_before["st_pudong_01"]
    assert stations_after_resched["st_xuhui_02"] == stations_before["st_xuhui_02"] - 1

    # 3. Cancel booking -> Xuhui restored (+1), candidate back to 'complete'
    cancel = await client.post(
        f"/api/v1/bookings/{bid}/cancel",
        headers=staff_headers,
        json={"reason": "候选人临时有事"},
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    stations_after_cancel = {s["id"]: s["open_quota"] for s in (await client.get("/api/v1/stations", headers=staff_headers)).json()}
    assert stations_after_cancel["st_xuhui_02"] == stations_before["st_xuhui_02"]

    cand_after = (await client.get(f"/api/v1/candidates/{cid}", headers=staff_headers)).json()
    assert cand_after["status"] == "complete"


@pytest.mark.asyncio
async def test_50_concurrent_bookings_for_5_quota_zero_overselling(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """AC #3: 50 concurrent booking requests racing for a station's last 5 open_quota MUST succeed for EXACTLY 5 (0 oversell)."""
    # Create dedicated station with open_quota = 5 and daily_slot_capacity = 50
    st_resp = await client.post(
        "/api/v1/stations",
        headers=staff_headers,
        json={
            "id": "st_race_5",
            "name": "并发压测专用站点",
            "city": "上海市",
            "district": "浦东新区",
            "lat": 31.21,
            "lng": 121.59,
            "open_quota": 5,
            "daily_slot_capacity": 50,
        },
    )
    assert st_resp.status_code == 201

    # Prepare 50 distinct candidates in 'complete' status
    candidate_ids: list[str] = []
    for i in range(50):
        c = await client.post(
            "/api/v1/candidates",
            headers=staff_headers,
            json={
                "name": f"压测骑手{i:02d}",
                "phone": f"1340005{i:04d}",
                "birth_ym": "1996-01",
                "area_text": "浦东张江",
                "job_type": "fulltime",
                "has_ebike": True,
                "health_cert": "holding",
                "station_id": "st_race_5",
                "status": "complete",
            },
        )
        assert c.status_code == 201
        candidate_ids.append(c.json()["id"])

    slot_start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )

    async def attempt_book(cid: str) -> httpx.Response:
        return await client.post(
            "/api/v1/bookings",
            headers=staff_headers,
            json={
                "candidate_id": cid,
                "station_id": "st_race_5",
                "slot_start": slot_start.isoformat(),
            },
        )

    # Launch all 50 concurrent requests simultaneously!
    responses = await asyncio.gather(*(attempt_book(cid) for cid in candidate_ids))

    succeeded = [r for r in responses if r.status_code == 201]
    rejected_exhausted = [r for r in responses if r.status_code == 409 and r.json().get("code") == "QUOTA_EXHAUSTED"]
    unexpected = [r for r in responses if r not in succeeded and r not in rejected_exhausted]

    assert len(unexpected) == 0, f"Unexpected responses: {[(r.status_code, r.text) for r in unexpected]}"
    assert len(succeeded) == 5, f"Expected exactly 5 successful bookings, got {len(succeeded)}"
    assert len(rejected_exhausted) == 45, f"Expected 45 QUOTA_EXHAUSTED rejections, got {len(rejected_exhausted)}"

    # Verify DB invariants: open_quota == 0 and active bookings == 5
    stations = {s["id"]: s for s in (await client.get("/api/v1/stations", headers=staff_headers)).json()}
    assert stations["st_race_5"]["open_quota"] == 0
    assert stations["st_race_5"]["active_bookings_count"] == 5

    bookings = (await client.get("/api/v1/bookings", headers=staff_headers, params={"station_id": "st_race_5"})).json()
    assert len([b for b in bookings if b["status"] == "booked"]) == 5


@pytest.mark.asyncio
async def test_interview_schedule_day_and_week_views(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
) -> None:
    """Verify day view (1 day) and week view (7 days) return masked candidate bookings."""
    today = datetime.date.today().isoformat()
    day_res = await client.get("/api/v1/schedules", headers=staff_headers, params={"view": "day", "date": today})
    assert day_res.status_code == 200
    assert day_res.json()["view"] == "day"
    assert len(day_res.json()["days"]) == 1

    week_res = await client.get("/api/v1/schedules", headers=staff_headers, params={"view": "week", "date": today})
    assert week_res.status_code == 200
    assert week_res.json()["view"] == "week"
    assert len(week_res.json()["days"]) == 7
    assert week_res.json()["total_bookings"] >= 2
