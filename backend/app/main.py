"""FastAPI Application Entrypoint for SalesSim AI."""

import logging
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from app.api.auth import admin_router, auth_router
from app.api.content_studio import router as content_studio_router
from app.api.cowork import router as cowork_router
from app.api.products import ensure_flagship_playbook_seeded, router as products_router
from app.api.sessions import router as sessions_router, shutdown_session_runtime
from app.api.rewards import router as rewards_router
from app.api.team import router as team_router
from app.api.system import router as system_router
from app.api.voice_agents import router as voice_agents_router
from app.auth import ensure_default_accounts_seeded
from app.config import settings
from app.database import AsyncSessionLocal, init_db, is_sqlite
from app.engines.speculator import speculator
from app.http_pool import close_shared_http_clients
from app.observability import ObservabilityMiddleware
from app.security import (
    RequestBodySizeLimitMiddleware,
    SafeGZipMiddleware,
    SecurityHeadersMiddleware,
    validate_production_security,
)

_APP_STARTED_AT = time.monotonic()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_production_security()
    await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_default_accounts_seeded(db)
        await ensure_flagship_playbook_seeded(db)
    yield
    await shutdown_session_runtime()
    speculator.shutdown()
    await close_shared_http_clients()


disable_docs = settings.resolved_disable_api_docs
app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    lifespan=lifespan,
    docs_url=None if disable_docs else "/docs",
    redoc_url=None if disable_docs else "/redoc",
    openapi_url=None if disable_docs else "/openapi.json",
)

app.add_middleware(SafeGZipMiddleware, min_size=512)
app.add_middleware(ObservabilityMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestBodySizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(system_router)
app.include_router(team_router)
app.include_router(rewards_router)
app.include_router(products_router)
app.include_router(sessions_router)
app.include_router(voice_agents_router)
app.include_router(content_studio_router)
app.include_router(cowork_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    req_id = getattr(request.state, "request_id", None) or request.headers.get("X-Request-ID")
    logger.exception("Unhandled error request_id=%s path=%s", req_id, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": req_id},
    )


@app.get("/health")
async def health_check() -> dict:
    return {"status": "ok", "service": settings.app_name}


@app.get("/health/ready")
async def readiness_check() -> dict:
    db_journal_mode = "non_sqlite"
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
            if is_sqlite:
                res = await db.execute(text("PRAGMA journal_mode"))
                db_journal_mode = str(res.scalar_one() or "unknown").lower()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database not ready") from exc
    return {
        "status": "ok",
        "service": settings.app_name,
        "database": "ok",
        "db_journal_mode": db_journal_mode,
        "uptime_seconds": round(max(0.0, time.monotonic() - _APP_STARTED_AT), 2),
    }
