"""Shared authentication helpers for HTTP integration tests."""

from httpx import AsyncClient
from app.auth import DEV_DEFAULT_ADMIN_PASSWORD, DEV_DEFAULT_LIMITED_PASSWORD, ensure_default_accounts_seeded
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.security import login_limiter, onboarding_limiter, session_create_limiter, turn_limiter


async def ensure_seeded_accounts() -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_default_accounts_seeded(db)


async def login_as_admin(client: AsyncClient) -> dict:
    login_limiter.reset_all()
    session_create_limiter.reset_all()
    turn_limiter.reset_all()
    onboarding_limiter.reset_all()
    await ensure_seeded_accounts()
    pwd = (settings.admin_password or "").strip() or DEV_DEFAULT_ADMIN_PASSWORD
    resp = await client.post(
        "/api/auth/login",
        json={"identifier": settings.admin_username, "password": pwd},
    )
    assert resp.status_code == 200, f"Admin login failed: {resp.status_code} {resp.text}"
    return resp.json()["user"]


async def login_as_limited(client: AsyncClient) -> dict:
    login_limiter.reset_all()
    session_create_limiter.reset_all()
    turn_limiter.reset_all()
    onboarding_limiter.reset_all()
    await ensure_seeded_accounts()
    pwd = (settings.limited_password or "").strip() or DEV_DEFAULT_LIMITED_PASSWORD
    resp = await client.post(
        "/api/auth/login",
        json={"identifier": settings.limited_username, "password": pwd},
    )
    assert resp.status_code == 200, f"Limited login failed: {resp.status_code} {resp.text}"
    return resp.json()["user"]
