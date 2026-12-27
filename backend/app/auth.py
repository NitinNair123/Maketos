"""Authentication, Password Hashing (Argon2id + PBKDF2-SHA256 fallback), HS256 JWT, RBAC & Quota Enforcement."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from argon2 import PasswordHasher, Type as Argon2Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.entities import CreditUsageLedger, Product, SimulationSession, User

logger = logging.getLogger(__name__)

_PBKDF2_ITERATIONS = 600_000
_PBKDF2_ALGO = "pbkdf2_sha256"
_ARGON2_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Argon2Type.ID,
)
_DEV_RUNTIME_SECRET = secrets.token_hex(32)
_DEV_SECRET_WARNED = False

# Used strictly when ENVIRONMENT=development and no explicit password is set in .env (e.g. clean pytest runs)
DEV_DEFAULT_ADMIN_PASSWORD = "AdminPass!2026"
DEV_DEFAULT_LIMITED_PASSWORD = "DemoPass!2026"

_STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _get_signing_secret() -> bytes:
    global _DEV_SECRET_WARNED
    configured = (settings.auth_secret_key or "").strip()
    if configured:
        return configured.encode("utf-8")
    if settings.is_production:
        raise RuntimeError("AUTH_SECRET_KEY must be configured in production.")
    if not _DEV_SECRET_WARNED:
        logger.warning(
            "AUTH_SECRET_KEY is not set; using ephemeral development signing key. "
            "Set AUTH_SECRET_KEY in .env before deploying."
        )
        _DEV_SECRET_WARNED = True
    return _DEV_RUNTIME_SECRET.encode("utf-8")


def hash_password(password: str) -> str:
    return _ARGON2_HASHER.hash(password)


_DUMMY_PASSWORD_HASH = hash_password("dummy-timing-guard-password")


async def hash_password_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


def needs_password_rehash(stored_hash: str | None) -> bool:
    if not stored_hash:
        return True
    if stored_hash.startswith("$argon2id$"):
        try:
            return _ARGON2_HASHER.check_needs_rehash(stored_hash)
        except InvalidHashError:
            return True
    return True


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not password or not stored_hash:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _ARGON2_HASHER.verify(stored_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            return False
        except Exception:
            return False
    try:
        algo, iters_str, salt_b64, expected_b64 = stored_hash.split("$", 3)
        if algo != _PBKDF2_ALGO:
            return False
        iters = int(iters_str)
        if iters < 10_000 or iters > 5_000_000:
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(expected_b64.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


async def verify_password_async(password: str, stored_hash: str | None) -> bool:
    return await asyncio.to_thread(verify_password, password, stored_hash)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_access_token(user: User, expires_minutes: int | None = None) -> str:
    now = int(time.time())
    ttl_minutes = expires_minutes if expires_minutes is not None else settings.access_token_expire_minutes
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user.id,
        "role": user.role,
        "tier": user.access_tier,
        "tv": int(user.token_version or 1),
        "iat": now,
        "exp": now + max(1, int(ttl_minutes)) * 60,
    }
    signing_input = f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}.{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    signature = hmac.new(_get_signing_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> dict | None:
    if not token or token.count(".") != 2:
        return None
    try:
        header_b64, payload_b64, sig_b64 = token.split(".", 2)
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if not isinstance(header, dict) or header.get("alg") != "HS256":
            return None
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        exp = int(payload.get("exp", 0))
        if exp <= int(time.time()):
            return None
        if not payload.get("sub"):
            return None
        return payload
    except Exception:
        return None


def set_auth_cookie(response: Response, token: str) -> None:
    samesite = (settings.cookie_samesite or "lax").strip().lower()
    if samesite not in {"lax", "strict", "none"}:
        samesite = "lax"
    max_age = max(60, int(settings.access_token_expire_minutes) * 60)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=settings.resolved_cookie_secure,
        samesite=samesite,
        max_age=max_age,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    samesite = (settings.cookie_samesite or "lax").strip().lower()
    if samesite not in {"lax", "strict", "none"}:
        samesite = "lax"
    response.delete_cookie(
        key=settings.cookie_name,
        httponly=True,
        secure=settings.resolved_cookie_secure,
        samesite=samesite,
        path="/",
    )


def _normalize_origin(raw: str) -> str:
    parsed = urlparse(raw)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    return raw.strip().rstrip("/").lower()


def _check_csrf_origin(request: Request) -> None:
    """Validate Origin/Referer on cookie-authenticated state-changing requests."""
    if request.method.upper() not in _STATE_CHANGING_METHODS:
        return
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    candidate = origin or referer
    if not candidate:
        if settings.is_production:
            raise HTTPException(status_code=403, detail="Cross-origin request blocked (missing Origin header).")
        return
    allowed = {_normalize_origin(o) for o in settings.allowed_origins_list if o}
    if _normalize_origin(candidate) not in allowed:
        raise HTTPException(status_code=403, detail="Cross-origin request blocked.")


def _extract_token(request: Request) -> tuple[str | None, bool]:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token, False
    cookie_token = request.cookies.get(settings.cookie_name)
    if cookie_token:
        return cookie_token, True
    return None, False


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token, from_cookie = _extract_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    if from_cookie:
        _check_csrf_origin(request)
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Session expired or invalid. Please sign in again.")
    user = await db.get(User, str(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is disabled or no longer exists.")
    if int(user.token_version or 1) != int(payload.get("tv", -1)):
        raise HTTPException(status_code=401, detail="Session has been revoked. Please sign in again.")
    await enforce_sarvam_credit_lock(db, user)
    return user


async def get_optional_user(request: Request, db: AsyncSession = Depends(get_db)) -> User | None:
    token, _ = _extract_token(request)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    user = await db.get(User, str(payload["sub"]))
    if not user or not user.is_active:
        return None
    if int(user.token_version or 1) != int(payload.get("tv", -1)):
        return None
    return user


def is_admin_user(user: User) -> bool:
    return user.role == "admin" and user.access_tier == "full"


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if not is_admin_user(current_user):
        raise HTTPException(status_code=403, detail="Admin access required.")
    return current_user


async def ensure_default_accounts_seeded(db: AsyncSession) -> None:
    """Idempotently seed Admin (full API access) and Limited (quota-protected) accounts."""
    admin_username = (settings.admin_username or "admin").strip().lower()
    admin_email = (settings.admin_email or "admin@salessim.local").strip().lower()
    limited_username = (settings.limited_username or "demo").strip().lower()
    limited_email = (settings.limited_email or "demo@salessim.local").strip().lower()

    admin_pwd = (settings.admin_password or "").strip()
    limited_pwd = (settings.limited_password or "").strip()

    if settings.is_production:
        if len(admin_pwd) < 12 or len(limited_pwd) < 12:
            raise RuntimeError("Production account seeding requires >= 12 char ADMIN_PASSWORD and LIMITED_PASSWORD.")
    else:
        if not admin_pwd:
            admin_pwd = DEV_DEFAULT_ADMIN_PASSWORD
        if not limited_pwd:
            limited_pwd = DEV_DEFAULT_LIMITED_PASSWORD

    # Seed Admin account if not present
    admin_res = await db.execute(
        select(User).where(or_(User.username == admin_username, User.email == admin_email)).limit(1)
    )
    if admin_res.scalar_one_or_none() is None:
        db.add(
            User(
                username=admin_username,
                email=admin_email,
                password_hash=hash_password(admin_pwd),
                auth_provider="local",
                display_name="Admin",
                role="admin",
                access_tier="full",
                is_active=True,
                token_version=1,
                daily_session_limit=None,
                daily_turn_limit=None,
                daily_tts_char_limit=None,
                daily_translate_limit=None,
                max_custom_products=None,
            )
        )

    # Seed Limited account if not present
    limited_res = await db.execute(
        select(User).where(or_(User.username == limited_username, User.email == limited_email)).limit(1)
    )
    if limited_res.scalar_one_or_none() is None:
        db.add(
            User(
                username=limited_username,
                email=limited_email,
                password_hash=hash_password(limited_pwd),
                auth_provider="local",
                display_name="Limited Demo",
                role="limited",
                access_tier="limited",
                is_active=True,
                token_version=1,
                daily_session_limit=settings.limited_daily_session_limit,
                daily_turn_limit=settings.limited_daily_turn_limit,
                daily_tts_char_limit=settings.limited_daily_tts_char_limit,
                daily_translate_limit=settings.limited_daily_translate_limit,
                max_custom_products=settings.limited_max_custom_products,
                sarvam_credit_limit=settings.limited_sarvam_credit_limit,
            )
        )

    await db.commit()


def _today_utc_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def compute_user_sarvam_credits(db: AsyncSession, user: User) -> float:
    """Compute cumulative Sarvam AI credits consumed by a user since their last admin reset."""
    stmt = select(CreditUsageLedger.unit_type, func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
        CreditUsageLedger.user_id == user.id,
        CreditUsageLedger.provider == "sarvam",
    )
    if user.sarvam_credits_reset_at is not None:
        stmt = stmt.where(CreditUsageLedger.created_at >= user.sarvam_credits_reset_at)
    stmt = stmt.group_by(CreditUsageLedger.unit_type)
    rows = (await db.execute(stmt)).all()
    total = 0.0
    for unit_type, units_sum in rows:
        units = float(units_sum or 0)
        if unit_type == "characters":
            total += units * settings.sarvam_credit_per_tts_char
        elif unit_type == "stt_requests":
            total += units * settings.sarvam_credit_per_stt_request
        elif unit_type == "translate_chars":
            total += units * settings.sarvam_credit_per_translate_char
        elif unit_type in ("turns", "rubric_turns", "debrief_turns"):
            total += units * settings.sarvam_credit_per_llm_turn
        elif unit_type == "doc_ai_pages":
            total += units * 0.50
    return round(total, 2)


async def enforce_sarvam_credit_lock(db: AsyncSession, user: User) -> None:
    """Auto-lock a limited/guest account until an admin re-enables it when Sarvam credits exceed its cap."""
    if user.access_tier == "full" or user.sarvam_credit_limit is None:
        return
    used = await compute_user_sarvam_credits(db, user)
    if used > user.sarvam_credit_limit:
        user.is_active = False
        user.token_version = int(user.token_version or 1) + 1
        await db.commit()
        raise HTTPException(
            status_code=403,
            detail=(
                f"Guest account locked: Sarvam AI usage ({used:g} credits) exceeded "
                f"{user.sarvam_credit_limit:g} credits. An administrator must re-enable this account."
            ),
        )


async def get_user_daily_usage(db: AsyncSession, user: User) -> dict:
    today_start = _today_utc_start()

    sessions_today = int(
        (
            await db.execute(
                select(func.count(SimulationSession.id)).where(
                    SimulationSession.user_id == user.id,
                    SimulationSession.created_at >= today_start,
                )
            )
        ).scalar_one()
        or 0
    )

    turns_today = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
                    CreditUsageLedger.user_id == user.id,
                    CreditUsageLedger.unit_type == "turns",
                    CreditUsageLedger.created_at >= today_start,
                )
            )
        ).scalar_one()
        or 0
    )

    tts_chars_today = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
                    CreditUsageLedger.user_id == user.id,
                    CreditUsageLedger.unit_type == "characters",
                    CreditUsageLedger.created_at >= today_start,
                )
            )
        ).scalar_one()
        or 0
    )

    translates_today = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
                    CreditUsageLedger.user_id == user.id,
                    CreditUsageLedger.unit_type == "translate_requests",
                    CreditUsageLedger.created_at >= today_start,
                )
            )
        ).scalar_one()
        or 0
    )

    custom_products_total = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(
                    Product.owner_user_id == user.id,
                    Product.is_builtin_template.is_(False),
                )
            )
        ).scalar_one()
        or 0
    )

    sarvam_credits_used = await compute_user_sarvam_credits(db, user)

    return {
        "sessions_today": sessions_today,
        "turns_today": turns_today,
        "tts_chars_today": tts_chars_today,
        "translates_today": translates_today,
        "custom_products_total": custom_products_total,
        "sarvam_credits_used": sarvam_credits_used,
    }


def coaching_eligible(user: User) -> bool:
    return (user.username or "").lower() != (settings.limited_username or "demo").strip().lower()


def coaching_granted(user: User) -> bool:
    if not coaching_eligible(user):
        return False
    if user.private_coaching is not None:
        return user.private_coaching
    return bool(settings.sarvam_practice_owner_id and user.id == settings.sarvam_practice_owner_id)


def serialize_user_profile(user: User, usage: dict | None = None) -> dict:
    full_access = user.access_tier == "full"
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "access_tier": user.access_tier,
        "is_active": user.is_active,
        "voice_recording_consent": user.voice_recording_consent,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "permissions": {
            "is_full_access": full_access,
            "can_access_admin": is_admin_user(user),
            "private_coaching": coaching_granted(user),
            "coaching_eligible": coaching_eligible(user),
            "can_use_voice_api": full_access or settings.limited_allow_voice_api,
            "can_use_elevenlabs": full_access or settings.limited_allow_elevenlabs,
        },
        "quotas": {
            "daily_session_limit": None if full_access else user.daily_session_limit,
            "daily_turn_limit": None if full_access else user.daily_turn_limit,
            "daily_tts_char_limit": None if full_access else user.daily_tts_char_limit,
            "daily_translate_limit": None if full_access else user.daily_translate_limit,
            "max_custom_products": None if full_access else user.max_custom_products,
            "sarvam_credit_limit": None if full_access else user.sarvam_credit_limit,
            "usage": usage,
        },
    }


async def enforce_session_quota(db: AsyncSession, user: User) -> None:
    await enforce_sarvam_credit_lock(db, user)
    if user.access_tier == "full" or user.daily_session_limit is None:
        return
    usage = await get_user_daily_usage(db, user)
    if usage["sessions_today"] >= user.daily_session_limit:
        raise HTTPException(
            status_code=429,
            detail=f"Daily call limit reached ({user.daily_session_limit} calls/day on Limited Access). Contact an admin for more quota.",
        )


async def enforce_turn_quota(db: AsyncSession, user: User) -> None:
    await enforce_sarvam_credit_lock(db, user)
    if user.access_tier == "full" or user.daily_turn_limit is None:
        return
    usage = await get_user_daily_usage(db, user)
    if usage["turns_today"] >= user.daily_turn_limit:
        raise HTTPException(
            status_code=429,
            detail=f"Daily turn limit reached ({user.daily_turn_limit} turns/day on Limited Access). Try again tomorrow or contact an admin.",
        )


async def enforce_translate_quota(db: AsyncSession, user: User) -> None:
    await enforce_sarvam_credit_lock(db, user)
    if user.access_tier == "full" or user.daily_translate_limit is None:
        return
    usage = await get_user_daily_usage(db, user)
    if usage["translates_today"] >= user.daily_translate_limit:
        raise HTTPException(
            status_code=429,
            detail=f"Daily translation limit reached ({user.daily_translate_limit}/day on Limited Access).",
        )


async def enforce_custom_product_quota(db: AsyncSession, user: User) -> None:
    if user.access_tier == "full" or user.max_custom_products is None:
        return
    usage = await get_user_daily_usage(db, user)
    if usage["custom_products_total"] >= user.max_custom_products:
        raise HTTPException(
            status_code=429,
            detail=f"Custom product limit reached ({user.max_custom_products} custom playbook max on Limited Access).",
        )
