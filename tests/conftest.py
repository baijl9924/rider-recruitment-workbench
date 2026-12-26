"""Shared pytest fixtures with isolated per-test SQLite DB and Staff/Candidate auth helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_workbench.db"
    return Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        seed_demo_data=True,
        jwt_secret="test-jwt-secret-32-bytes-minimum-key",
        vault_hmac_secret="test-vault-hmac-secret-32-bytes-key",
        webhook_default_secret="test-webhook-hmac-signing-secret-key",
        webhook_base_backoff_seconds=2,
        webhook_max_attempts=3,
    )


@pytest_asyncio.fixture
async def client(test_settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings_override=test_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac


@pytest_asyncio.fixture
async def staff_headers(client: httpx.AsyncClient) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/staff/token",
        json={"user_id": "recruiter_lin", "role": "recruiter"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def auditor_headers(client: httpx.AsyncClient) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/staff/token",
        json={"user_id": "auditor_sun", "role": "auditor"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
