"""AC #3 Concurrency Stress Script: 50 concurrent bookings racing for the last 5 slots at a station.

Proves ZERO overselling:
  - Exactly 5 bookings succeed (HTTP 201)
  - Exactly 45 requests are cleanly rejected (HTTP 409 QUOTA_EXHAUSTED)
  - 0 server errors (5xx)
  - Final station open_quota == 0 and active bookings == 5
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import time
import uuid

import httpx


async def run_stress(base_url: str, concurrency: int, quota: int) -> dict:
    base = base_url.rstrip("/")
    station_id = f"st_stress_{uuid.uuid4().hex[:6]}"
    run_tag = uuid.uuid4().hex[:4]

    async with httpx.AsyncClient(timeout=60.0) as client:
        tok_resp = await client.post(
            f"{base}/api/v1/auth/staff/token",
            json={"user_id": "ops_zheng", "role": "ops"},
        )
        tok_resp.raise_for_status()
        headers = {"Authorization": f"Bearer {tok_resp.json()['access_token']}"}

        # 1. Provision dedicated stress-test station with exact remaining quota = 5
        st_resp = await client.post(
            f"{base}/api/v1/stations",
            headers=headers,
            json={
                "id": station_id,
                "name": f"并发压测站-{run_tag}",
                "city": "上海市",
                "district": "浦东新区",
                "lat": 31.205,
                "lng": 121.601,
                "open_quota": quota,
                "daily_slot_capacity": max(concurrency, quota),
            },
        )
        st_resp.raise_for_status()

        # 2. Provision N distinct synthetic candidates in 'complete' status
        prefix = f"13{int(time.time()) % 10}9{uuid.uuid4().int % 1000:03d}"
        candidate_ids: list[str] = []
        for i in range(concurrency):
            phone = f"{prefix}{i:04d}"[:11]
            c_resp = await client.post(
                f"{base}/api/v1/candidates",
                headers=headers,
                json={
                    "name": f"压测骑手{i:02d}",
                    "phone": phone,
                    "birth_ym": "1995-06",
                    "area_text": "浦东新区张江镇",
                    "job_type": "fulltime",
                    "has_ebike": True,
                    "health_cert": "holding",
                    "station_id": station_id,
                    "status": "complete",
                },
            )
            c_resp.raise_for_status()
            candidate_ids.append(c_resp.json()["id"])

        slot_start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )

        # 3. Fire all N concurrent booking requests simultaneously
        t0 = time.perf_counter()

        async def book_one(cid: str) -> tuple[int, str]:
            r = await client.post(
                f"{base}/api/v1/bookings",
                headers=headers,
                json={
                    "candidate_id": cid,
                    "station_id": station_id,
                    "slot_start": slot_start.isoformat(),
                    "notes": "AC#3 50-way concurrency stress test",
                },
            )
            code = r.json().get("code", "OK") if r.status_code != 201 else "CREATED"
            return r.status_code, code

        results = await asyncio.gather(*(book_one(cid) for cid in candidate_ids))
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        created = sum(1 for status, _ in results if status == 201)
        quota_exhausted = sum(1 for status, code in results if status == 409 and code == "QUOTA_EXHAUSTED")
        other_errors = [(status, code) for status, code in results if not (status == 201 or (status == 409 and code == "QUOTA_EXHAUSTED"))]

        # 4. Verify final station quota & booking count in DB
        stations = {s["id"]: s for s in (await client.get(f"{base}/api/v1/stations", headers=headers)).json()}
        final_quota = stations[station_id]["open_quota"]
        bookings = (await client.get(f"{base}/api/v1/bookings", headers=headers, params={"station_id": station_id})).json()
        active_bookings = len([b for b in bookings if b["status"] == "booked"])

        report = {
            "station_id": station_id,
            "concurrency": concurrency,
            "initial_quota": quota,
            "elapsed_ms": elapsed_ms,
            "http_201_created": created,
            "http_409_quota_exhausted": quota_exhausted,
            "other_errors": other_errors,
            "final_open_quota": final_quota,
            "final_active_bookings": active_bookings,
            "oversell_count": max(0, active_bookings - quota),
            "passed": (
                created == quota
                and quota_exhausted == (concurrency - quota)
                and len(other_errors) == 0
                and final_quota == 0
                and active_bookings == quota
            ),
        }
        return report


def main() -> None:
    parser = argparse.ArgumentParser(description="50-concurrent-booking vs 5-quota zero-oversell stress test.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--quota", type=int, default=5)
    args = parser.parse_args()

    report = asyncio.run(run_stress(args.base_url, args.concurrency, args.quota))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
