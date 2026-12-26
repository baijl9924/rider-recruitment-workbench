"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"
    app_name: str = "rider-recruitment-workbench"
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite+aiosqlite:///./workbench_dev.db"
    redis_url: str = ""

    jwt_secret: str = "dev-workbench-jwt-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_seconds: int = 28800

    vault_mode: str = "mock"  # "mock" | "http"
    vault_base_url: str = "http://localhost:8005"
    vault_service_token: str = ""
    vault_hmac_secret: str = "dev-vault-token-hmac-secret-change-in-production-32b"

    webhook_default_secret: str = "dev-webhook-hmac-signing-secret-change-in-production"
    webhook_max_attempts: int = 5
    webhook_base_backoff_seconds: int = 5
    webhook_timeout_seconds: float = 5.0

    llm_provider: str = "local_mock"
    llm_base_url: str = "http://localhost:8001/v1"
    llm_model: str = "local-mock-recruiter-v1"
    llm_api_key: str = ""

    seed_demo_data: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
