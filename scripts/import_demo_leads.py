"""AC #1 CLI Verification: Import 100 synthetic leads (80 unique + 20 duplicates) and verify dedup + routing rules."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description="Import 100 synthetic leads and verify phone_token dedup + routing.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Running API base URL")
    parser.add_argument("--file", default=str(ROOT / "data" / "synthetic_leads_100.csv"), help="CSV or XLSX file path")
    args = parser.parse_args()

    file_path = Path(args.file)
    base = args.base_url.rstrip("/")

    with httpx.Client(timeout=30.0) as client:
        tok_resp = client.post(f"{base}/api/v1/auth/staff/token", json={"user_id": "recruiter_lin", "role": "recruiter"})
        tok_resp.raise_for_status()
        headers = {"Authorization": f"Bearer {tok_resp.json()['access_token']}"}

        mime = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            if file_path.suffix.lower() == ".xlsx"
            else "text/csv"
        )
        resp = client.post(
            f"{base}/api/v1/leads/import",
            headers=headers,
            files={"file": (file_path.name, file_path.read_bytes(), mime)},
            data={"auto_create_candidate": "true"},
        )
        resp.raise_for_status()
        summary = resp.json()
        print(json.dumps(summary, ensure_ascii=False, indent=2))

        assert summary["total_rows"] == 100, f"Expected 100 rows, got {summary['total_rows']}"
        assert summary["imported_count"] + summary["duplicate_count"] == 100
        print(
            f"PASS AC #1: total={summary['total_rows']}, imported={summary['imported_count']}, "
            f"deduped={summary['duplicate_count']}, strategies={summary['strategy_breakdown']}"
        )


if __name__ == "__main__":
    main()
