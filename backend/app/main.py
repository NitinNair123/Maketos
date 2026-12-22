"""FastAPI Application Entrypoint for SalesSim AI."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.products import ensure_flagship_playbook_seeded, router as products_router
from app.api.sessions import router as sessions_router
from app.api.system import router as system_router
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.http_pool import close_shared_http_clients


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_flagship_playbook_seeded(db)
    yield
    await close_shared_http_clients()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:3000", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(system_router)
app.include_router(products_router)
app.include_router(sessions_router)


@app.get("/health")
async def health_check() -> dict:
    return {"status": "ok", "service": settings.app_name}
