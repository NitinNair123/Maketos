"""Authentication & Admin User Management API Endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    _DUMMY_PASSWORD_HASH,
    _check_csrf_origin,
    _extract_token,
    clear_auth_cookie,
    create_access_token,
    enforce_sarvam_credit_lock,
    get_current_user,
    get_optional_user,
    get_user_daily_usage,
    hash_password_async,
    needs_password_rehash,
    require_admin,
    serialize_user_profile,
    coaching_eligible,
    set_auth_cookie,
    verify_password_async,
)
from app.config import settings
from app.database import get_db
from app.models.entities import User
from app.security import get_client_ip, login_limiter, password_change_limiter

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
admin_router = APIRouter(prefix="/api/admin", tags=["admin"])


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class LogoutRequest(BaseModel):
    logout_all: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class AdminCreateUserRequest(BaseModel):
    private_coaching: bool = False
    username: str = Field(min_length=2, max_length=64)
    email: str = Field(min_length=3, max_length=255)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=256)
    role: Literal["admin", "limited"] = "limited"
    daily_session_limit: int | None = Field(default=None, ge=0, le=10_000)
    daily_turn_limit: int | None = Field(default=None, ge=0, le=100_000)
    daily_tts_char_limit: int | None = Field(default=None, ge=0, le=5_000_000)
    daily_translate_limit: int | None = Field(default=None, ge=0, le=10_000)
    max_custom_products: int | None = Field(default=None, ge=0, le=1_000)
    sarvam_credit_limit: float | None = Field(default=None, ge=0, le=100_000)


class AdminUpdateUserRequest(BaseModel):
    private_coaching: bool | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: Literal["admin", "limited"] | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=256)
    daily_session_limit: int | None = Field(default=None, ge=0, le=10_000)
    daily_turn_limit: int | None = Field(default=None, ge=0, le=100_000)
    daily_tts_char_limit: int | None = Field(default=None, ge=0, le=5_000_000)
    daily_translate_limit: int | None = Field(default=None, ge=0, le=10_000)
    max_custom_products: int | None = Field(default=None, ge=0, le=1_000)
    sarvam_credit_limit: float | None = Field(default=None, ge=0, le=100_000)


@auth_router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict:
    ident = body.identifier.strip().lower()
    rate_key = f"{get_client_ip(request)}:{ident}"
    login_limiter.check_or_raise(
        rate_key,
        detail="Too many failed login attempts. Please wait 15 minutes before trying again.",
    )

    res = await db.execute(
        select(User)
        .where(or_(func.lower(User.username) == ident, func.lower(User.email) == ident))
        .limit(1)
    )
    user = res.scalar_one_or_none()

    pw_ok = await verify_password_async(body.password, user.password_hash if user else _DUMMY_PASSWORD_HASH)
    if not user or not pw_ok:
        login_limiter.record(rate_key)
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account is locked. An administrator must re-enable it.",
        )
    await enforce_sarvam_credit_lock(db, user)

    login_limiter.clear(rate_key)
    if needs_password_rehash(user.password_hash):
        user.password_hash = await hash_password_async(body.password)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user)
    set_auth_cookie(response, token)
    usage = await get_user_daily_usage(db, user)
    return {
        "user": serialize_user_profile(user, usage),
        "access_token_expires_in_minutes": settings.access_token_expire_minutes,
    }


@auth_router.post("/demo-login")
async def demo_login(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """1-click login into the quota-protected public guest demo account (respects active lock & credit cap)."""
    _check_csrf_origin(request)
    if not settings.allow_guest_demo:
        raise HTTPException(403, "Guest sign-in is disabled in this workspace.")
    rate_key = f"demo-login:{get_client_ip(request)}"
    login_limiter.hit_or_raise(
        rate_key,
        detail="Too many demo sign-in attempts. Please wait a few minutes.",
    )
    demo_name = (settings.limited_username or "demo").strip().lower()
    res = await db.execute(
        select(User)
        .where(func.lower(User.username) == demo_name, User.access_tier == "limited")
        .limit(1)
    )
    user = res.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Demo guest account is currently locked or disabled.",
        )
    await enforce_sarvam_credit_lock(db, user)

    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user)
    set_auth_cookie(response, token)
    usage = await get_user_daily_usage(db, user)
    return {
        "user": serialize_user_profile(user, usage),
        "access_token_expires_in_minutes": settings.access_token_expire_minutes,
    }


@auth_router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    body: LogoutRequest | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _, from_cookie = _extract_token(request)
    if from_cookie:
        _check_csrf_origin(request)
    if body and body.logout_all and current_user is not None:
        current_user.token_version = int(current_user.token_version or 1) + 1
        await db.commit()
    clear_auth_cookie(response)
    return {"ok": True}


@auth_router.get("/me")
async def get_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    usage = await get_user_daily_usage(db, current_user)
    return serialize_user_profile(current_user, usage)


@auth_router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if current_user.access_tier != "full":
        raise HTTPException(
            status_code=403,
            detail="Password changes are disabled for limited demo accounts.",
        )
    password_change_limiter.hit_or_raise(
        f"pwchg:{current_user.id}",
        detail="Too many password change attempts. Please wait 15 minutes.",
    )
    if not await verify_password_async(body.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="New password must be different from current password.")

    current_user.password_hash = await hash_password_async(body.new_password)
    current_user.token_version = int(current_user.token_version or 1) + 1
    await db.commit()
    await db.refresh(current_user)

    new_token = create_access_token(current_user)
    set_auth_cookie(response, new_token)
    return {"ok": True}


@admin_router.get("/users")
async def list_users(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(select(User).order_by(User.created_at.asc()))
    users = res.scalars().all()
    items = []
    for u in users:
        usage = await get_user_daily_usage(db, u)
        items.append(serialize_user_profile(u, usage))
    return {"users": items}


@admin_router.post("/users")
async def create_user(
    body: AdminCreateUserRequest,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    username = body.username.strip().lower()
    email = body.email.strip().lower()
    existing = await db.execute(
        select(User).where(or_(func.lower(User.username) == username, func.lower(User.email) == email)).limit(1)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Username or email already exists.")

    is_admin = body.role == "admin"
    user = User(
        username=username,
        private_coaching=body.private_coaching,
        email=email,
        display_name=body.display_name.strip(),
        password_hash=await hash_password_async(body.password),
        auth_provider="local",
        role=body.role,
        access_tier="full" if is_admin else "limited",
        is_active=True,
        token_version=1,
        daily_session_limit=None if is_admin else (
            body.daily_session_limit if body.daily_session_limit is not None else settings.limited_daily_session_limit
        ),
        daily_turn_limit=None if is_admin else (
            body.daily_turn_limit if body.daily_turn_limit is not None else settings.limited_daily_turn_limit
        ),
        daily_tts_char_limit=None if is_admin else (
            body.daily_tts_char_limit if body.daily_tts_char_limit is not None else settings.limited_daily_tts_char_limit
        ),
        daily_translate_limit=None if is_admin else (
            body.daily_translate_limit if body.daily_translate_limit is not None else settings.limited_daily_translate_limit
        ),
        max_custom_products=None if is_admin else (
            body.max_custom_products if body.max_custom_products is not None else settings.limited_max_custom_products
        ),
        sarvam_credit_limit=None if is_admin else (
            body.sarvam_credit_limit if body.sarvam_credit_limit is not None else settings.limited_sarvam_credit_limit
        ),
    )
    if body.private_coaching and not coaching_eligible(user):
        raise HTTPException(status_code=400, detail="Shared demo accounts cannot use private coaching.")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    usage = await get_user_daily_usage(db, user)
    return {"user": serialize_user_profile(user, usage)}


@admin_router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    body: AdminUpdateUserRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.id == admin.id:
        if body.is_active is False:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own admin account.")
        if body.role is not None and body.role != "admin":
            raise HTTPException(status_code=400, detail="You cannot demote your own admin account.")

    if body.private_coaching is not None:
        if body.private_coaching and not coaching_eligible(user):
            raise HTTPException(status_code=400, detail="Shared demo accounts cannot use private coaching.")
        user.private_coaching = body.private_coaching

    if body.display_name is not None:
        user.display_name = body.display_name.strip()

    if body.role is not None:
        user.role = body.role
        user.access_tier = "full" if body.role == "admin" else "limited"
        if body.role == "admin":
            user.daily_session_limit = None
            user.daily_turn_limit = None
            user.daily_tts_char_limit = None
            user.daily_translate_limit = None
            user.max_custom_products = None
            user.sarvam_credit_limit = None
        else:
            if user.daily_session_limit is None:
                user.daily_session_limit = settings.limited_daily_session_limit
            if user.daily_turn_limit is None:
                user.daily_turn_limit = settings.limited_daily_turn_limit
            if user.daily_tts_char_limit is None:
                user.daily_tts_char_limit = settings.limited_daily_tts_char_limit
            if user.daily_translate_limit is None:
                user.daily_translate_limit = settings.limited_daily_translate_limit
            if user.max_custom_products is None:
                user.max_custom_products = settings.limited_max_custom_products
            if user.sarvam_credit_limit is None:
                user.sarvam_credit_limit = settings.limited_sarvam_credit_limit

    if body.is_active is not None:
        if not body.is_active and user.is_active:
            user.token_version = int(user.token_version or 1) + 1
        elif body.is_active and not user.is_active and user.access_tier == "limited":
            # Reset Sarvam credit lock window when admin manually re-enables a locked guest account
            user.sarvam_credits_reset_at = datetime.now(timezone.utc)
        user.is_active = body.is_active

    if body.password is not None:
        user.password_hash = await hash_password_async(body.password)
        user.token_version = int(user.token_version or 1) + 1

    if user.access_tier == "limited":
        if body.daily_session_limit is not None:
            user.daily_session_limit = body.daily_session_limit
        if body.daily_turn_limit is not None:
            user.daily_turn_limit = body.daily_turn_limit
        if body.daily_tts_char_limit is not None:
            user.daily_tts_char_limit = body.daily_tts_char_limit
        if body.daily_translate_limit is not None:
            user.daily_translate_limit = body.daily_translate_limit
        if body.max_custom_products is not None:
            user.max_custom_products = body.max_custom_products
        if body.sarvam_credit_limit is not None:
            user.sarvam_credit_limit = body.sarvam_credit_limit

    await db.commit()
    await db.refresh(user)
    usage = await get_user_daily_usage(db, user)
    return {"user": serialize_user_profile(user, usage)}
