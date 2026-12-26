"""FastAPI entrypoint for Rider Recruitment Workbench (Task 3/5, Shared Interface Contract v1)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import (
    auth,
    bookings,
    candidates,
    leads,
    mock_agent,
    mock_vault,
    stations,
    webhooks,
)
from app.config import Settings, get_settings
from app.core.errors import AppError
from app.db.seed import seed_demo_data
from app.db.session import create_engine_and_sessionmaker, init_db
from app.services.outbox_service import MockWebhookReceiverStore
from app.services.vault_client import VaultClient


def create_app(settings_override: Settings | None = None) -> FastAPI:
    cfg = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine, session_factory = create_engine_and_sessionmaker(cfg.database_url)
        await init_db(engine)
        app.state.settings = cfg
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.vault_client = VaultClient(cfg)
        app.state.mock_webhook_store = MockWebhookReceiverStore()

        if cfg.seed_demo_data:
            async with session_factory() as session:
                await seed_demo_data(session, vault=app.state.vault_client)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Rider Recruitment Workbench & Business Services (Task 3/5)",
        version="1.0.0",
        description=(
            "骑手招聘 Agent 化信息收集平台 · 任务 3/5：招聘工作台与业务服务。"
            "严格遵循「共用接口契约 v1」：REST `/api/v1`、统一 `{code, message}` 错误体、"
            "员工 Bearer JWT、8 态候选人严格状态机、线索去重与分配引擎、并发安全零超卖预约、"
            "Transactional Outbox + HMAC-SHA256 Webhook 推送，以及 React + Ant Design 个人水印工作台。"
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Unified Contract v1 Error Envelope: {code, message} ---
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in exc.errors())
        return JSONResponse(status_code=422, content={"code": "VALIDATION_ERROR", "message": details})

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": f"HTTP_{exc.status_code}", "message": str(exc.detail)},
        )

    @app.get("/healthz", tags=["Health"])
    async def healthz() -> dict:
        return {
            "status": "ok",
            "service": cfg.app_name,
            "contract": "shared-interface-contract-v1",
            "vault_mode": cfg.vault_mode,
        }

    # Mount all /api/v1 routers
    prefix = cfg.api_prefix.rstrip("/")
    app.include_router(auth.router, prefix=prefix)
    app.include_router(candidates.router, prefix=prefix)
    app.include_router(leads.router, prefix=prefix)
    app.include_router(stations.router, prefix=prefix)
    app.include_router(bookings.router, prefix=prefix)
    app.include_router(webhooks.router, prefix=prefix)
    app.include_router(mock_vault.router, prefix=prefix)
    app.include_router(mock_agent.router, prefix=prefix)

    # Serve built React + Ant Design PC Workbench SPA when frontend/dist exists
    dist_dir = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    if (dist_dir / "index.html").exists():

        @app.get("/", include_in_schema=False)
        async def serve_spa_root() -> FileResponse:
            return FileResponse(dist_dir / "index.html")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa_fallback(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json", "healthz"):
                raise StarletteHTTPException(status_code=404, detail="Not Found")
            candidate_file = dist_dir / full_path
            if candidate_file.is_file():
                return FileResponse(candidate_file)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
