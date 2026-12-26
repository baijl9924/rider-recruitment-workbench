"""Live end-to-end HTTP smoke test against a running uvicorn or Docker Compose instance."""

from __future__ import annotations

import argparse
import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    with httpx.Client(timeout=20.0) as client:
        # 1. Health & OpenAPI & SPA root
        h = client.get(f"{base}/healthz")
        assert h.status_code == 200 and h.json()["status"] == "ok"
        oa = client.get(f"{base}/openapi.json")
        assert oa.status_code == 200 and oa.json()["openapi"].startswith("3.1")
        spa = client.get(f"{base}/")
        assert spa.status_code == 200 and "骑手招聘工作台" in spa.text

        # 2. Staff JWT login
        tok = client.post(f"{base}/api/v1/auth/staff/token", json={"user_id": "recruiter_lin", "role": "recruiter"})
        assert tok.status_code == 200
        headers = {"Authorization": f"Bearer {tok.json()['access_token']}"}
        assert "林招聘 · EMP-1001" in tok.json()["staff"]["watermark_text"]

        # 3. Masked candidates list
        cands = client.get(f"{base}/api/v1/candidates", headers=headers)
        assert cands.status_code == 200
        assert len(cands.json()["items"]) >= 8
        assert "13800008001" not in cands.text

        # 4. Station recommendations
        recs = client.get(f"{base}/api/v1/stations/recommend", headers=headers, params={"lat": 31.2047, "lng": 121.6024})
        assert recs.status_code == 200 and len(recs.json()["items"]) >= 4

        # 5. Schedules
        sched = client.get(f"{base}/api/v1/schedules", headers=headers, params={"view": "week"})
        assert sched.status_code == 200 and len(sched.json()["days"]) == 7

        print(f"PASS live smoke test against {base}: healthz, OpenAPI 3.1, SPA HTML, JWT, masked candidates, Haversine recommend, schedules OK!")


if __name__ == "__main__":
    main()
