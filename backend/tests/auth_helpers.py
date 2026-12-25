"""Shared authentication helpers for HTTP integration tests."""

from httpx import AsyncClient
from sqlalchemy import select
from app.auth import DEV_DEFAULT_ADMIN_PASSWORD, DEV_DEFAULT_LIMITED_PASSWORD, ensure_default_accounts_seeded
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.models.entities import User
from app.security import login_limiter, onboarding_limiter, session_create_limiter, turn_limiter


async def ensure_seeded_accounts(target_username: str | None = None) -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_default_accounts_seeded(db)
        admin_username = (settings.admin_username or "admin").strip().lower()
        limited_username = (settings.limited_username or "demo").strip().lower()
        usernames = (
            [target_username.strip().lower()]
            if target_username
            else [admin_username, limited_username]
        )
        res = await db.execute(select(User).where(User.username.in_(usernames)))
        changed = False
        for user in res.scalars().all():
            if not user.is_active or user.sarvam_credits_reset_at is not None:
                user.is_active = True
                user.sarvam_credits_reset_at = None
                changed = True
        if changed:
            await db.commit()


async def login_as_admin(client: AsyncClient) -> dict:
    login_limiter.reset_all()
    session_create_limiter.reset_all()
    turn_limiter.reset_all()
    onboarding_limiter.reset_all()
    admin_username = (settings.admin_username or "admin").strip().lower()
    await ensure_seeded_accounts(target_username=admin_username)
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
    limited_username = (settings.limited_username or "demo").strip().lower()
    await ensure_seeded_accounts(target_username=limited_username)
    pwd = (settings.limited_password or "").strip() or DEV_DEFAULT_LIMITED_PASSWORD
    resp = await client.post(
        "/api/auth/login",
        json={"identifier": settings.limited_username, "password": pwd},
    )
    assert resp.status_code == 200, f"Limited login failed: {resp.status_code} {resp.text}"
    return resp.json()["user"]
