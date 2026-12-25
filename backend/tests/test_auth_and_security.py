"""Comprehensive tests for authentication, RBAC (Admin vs Limited), quotas, IDOR, CSRF, and security headers."""

from unittest.mock import patch
import pytest
from httpx import ASGITransport, AsyncClient

from app.auth import (
    DEV_DEFAULT_ADMIN_PASSWORD,
    DEV_DEFAULT_LIMITED_PASSWORD,
    hash_password,
    verify_password,
)
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.main import app
from app.models.domain import PinnedVoiceProfile
from app.models.entities import CreditUsageLedger, User
from app.security import login_limiter, validate_production_security
from app.voice.router import synthesize_pinned_customer_voice
from tests.auth_helpers import ensure_seeded_accounts, login_as_admin, login_as_limited


def test_password_hashing_and_constant_time_verify():
    pw = "SuperStrong!Pass99"
    hashed = hash_password(pw)
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password(pw, hashed) is True
    assert verify_password("wrong", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password(pw, None) is False


def test_production_security_gate():
    with (
        patch.object(settings, "environment", "production"),
        patch.object(settings, "auth_secret_key", "too-short"),
    ):
        with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
            validate_production_security()

    with (
        patch.object(settings, "environment", "production"),
        patch.object(settings, "auth_secret_key", "a" * 64),
        patch.object(settings, "admin_password", "short"),
    ):
        with pytest.raises(RuntimeError, match="ADMIN_PASSWORD"):
            validate_production_security()


@pytest.mark.asyncio
async def test_unauthenticated_routes_rejected_and_security_headers_present():
    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.headers.get("x-content-type-options") == "nosniff"
        assert health.headers.get("x-frame-options") == "DENY"
        assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert "microphone=(self)" in (health.headers.get("permissions-policy") or "")

        assert (await client.get("/api/system/status")).status_code == 401
        assert (await client.get("/api/products")).status_code == 401
        assert (await client.get("/api/admin/users")).status_code == 401
        assert (
            await client.post(
                "/api/sessions",
                json={"product_id": "nonexistent", "voice_strategy": "silent_dev"},
            )
        ).status_code == 401


@pytest.mark.asyncio
async def test_admin_and_limited_rbac_idor_and_quotas():
    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)

    # Admin logs in, gets HttpOnly cookie, creates session, accesses /api/admin/users
    async with AsyncClient(transport=transport, base_url="http://test") as admin_client:
        admin_user = await login_as_admin(admin_client)
        assert admin_user["role"] == "admin"
        assert admin_user["access_tier"] == "full"

        admin_list = await admin_client.get("/api/admin/users")
        assert admin_list.status_code == 200
        assert len(admin_list.json()["users"]) >= 2

        prods = (await admin_client.get("/api/products")).json()
        jee_id = prods[0]["id"]
        admin_sess = await admin_client.post(
            "/api/sessions",
            json={"product_id": jee_id, "voice_strategy": "silent_dev"},
        )
        assert admin_sess.status_code == 200
        admin_sid = admin_sess.json()["session_id"]

    # Limited user logs in
    async with AsyncClient(transport=transport, base_url="http://test") as limited_client:
        limited_user = await login_as_limited(limited_client)
        assert limited_user["role"] == "limited"
        assert limited_user["access_tier"] == "limited"

        # Cannot access admin API
        assert (await limited_client.get("/api/admin/users")).status_code == 403

        # Cannot hijack shared demo account password
        pw_change = await limited_client.post(
            "/api/auth/change-password",
            json={"current_password": DEV_DEFAULT_LIMITED_PASSWORD, "new_password": "Hijacked!Password99"},
        )
        assert pw_change.status_code == 403

        # Cannot read or delete admin's session (IDOR protection returns 404)
        assert (await limited_client.get(f"/api/sessions/{admin_sid}")).status_code == 404
        assert (await limited_client.delete(f"/api/sessions/{admin_sid}")).status_code == 404

        # Tighten quota on this limited user to 1 session/day & 1 turn/day directly in DB for deterministic test
        async with AsyncSessionLocal() as db:
            u = await db.get(User, limited_user["id"])
            assert u is not None
            orig_sess_lim = u.daily_session_limit
            orig_turn_lim = u.daily_turn_limit
            u.daily_session_limit = 0
            u.daily_turn_limit = 0
            await db.commit()

        try:
            blocked_sess = await limited_client.post(
                "/api/sessions",
                json={"product_id": jee_id, "voice_strategy": "silent_dev"},
            )
            assert blocked_sess.status_code == 429
            assert "limit" in blocked_sess.json()["detail"].lower()
        finally:
            async with AsyncSessionLocal() as db:
                u = await db.get(User, limited_user["id"])
                if u is not None:
                    u.daily_session_limit = orig_sess_lim
                    u.daily_turn_limit = orig_turn_lim
                    await db.commit()

    # Clean up admin session
    async with AsyncClient(transport=transport, base_url="http://test") as admin_client:
        await login_as_admin(admin_client)
        await admin_client.delete(f"/api/sessions/{admin_sid}")


@pytest.mark.asyncio
async def test_login_bruteforce_rate_limit():
    await ensure_seeded_accounts()
    login_limiter.reset_all()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(8):
            r = await client.post(
                "/api/auth/login",
                json={"identifier": "nobody_brute", "password": "wrong-password"},
            )
            assert r.status_code == 401
        r_blocked = await client.post(
            "/api/auth/login",
            json={"identifier": "nobody_brute", "password": "wrong-password"},
        )
        assert r_blocked.status_code == 429
        assert "Retry-After" in r_blocked.headers
    login_limiter.reset_all()


@pytest.mark.asyncio
async def test_logout_all_revokes_previous_token():
    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_limited(client)
        old_cookie = client.cookies.get(settings.cookie_name)
        assert old_cookie

        me_ok = await client.get("/api/auth/me")
        assert me_ok.status_code == 200

        logout_resp = await client.post("/api/auth/logout", json={"logout_all": True})
        assert logout_resp.status_code == 200

        # Trying to reuse the revoked token must return 401
        reused = await client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {old_cookie}"},
        )
        assert reused.status_code == 401


@pytest.mark.asyncio
async def test_csrf_cross_origin_cookie_post_blocked():
    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        evil = await client.post(
            "/api/system/consent",
            json={"voice_recording_consent": True},
            headers={"Origin": "https://evil.example"},
        )
        assert evil.status_code == 403


@pytest.mark.asyncio
async def test_limited_user_tts_cap_degrades_to_browser_fallback():
    from sqlalchemy import delete

    await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_seeded_accounts()
        # Seed a fake usage record exceeding a tiny cap of 5 chars
        user = User(
            username=None,
            email=None,
            display_name="Cap Test",
            role="limited",
            access_tier="limited",
            daily_tts_char_limit=5,
        )
        db.add(user)
        await db.flush()
        db.add(
            CreditUsageLedger(
                user_id=user.id,
                provider="sarvam",
                unit_type="characters",
                units_used=100,
            )
        )
        await db.commit()

        pinned = PinnedVoiceProfile(
            provider="sarvam",
            voice_id="kabir_hi_conversational",
            voice_label="Kabir",
            gender="male",
            language_code="hi-IN",
        )
        try:
            res = await synthesize_pinned_customer_voice(
                db=db,
                text="Namaste, kaise hain?",
                pinned_voice=pinned,
                emotion="neutral",
                user_id=user.id,
                user_tts_char_limit=5,
                allow_elevenlabs=False,
            )
            assert res.use_browser_speech_fallback is True
            assert res.characters_billed == 0
        finally:
            await db.execute(delete(CreditUsageLedger).where(CreditUsageLedger.user_id == user.id))
            await db.delete(user)
            await db.commit()


@pytest.mark.asyncio
async def test_limited_account_auto_locks_above_100_sarvam_credits_until_admin_reenables():
    from sqlalchemy import delete
    from app.auth import compute_user_sarvam_credits

    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as lim_client:
        limited_user = await login_as_limited(lim_client)
        uid = limited_user["id"]

        # Seed Sarvam TTS usage exceeding 100 credits (40,000 chars * 0.003 = 120 credits)
        async with AsyncSessionLocal() as db:
            row = CreditUsageLedger(
                user_id=uid,
                provider="sarvam",
                unit_type="characters",
                units_used=40_000,
            )
            db.add(row)
            await db.commit()
            row_id = row.id

        try:
            # Next authenticated call must immediately auto-lock the account (403)
            locked = await lim_client.get("/api/auth/me")
            assert locked.status_code == 403
            assert "100" in locked.json()["detail"]

            # Attempting to log back in while locked must also return 403
            relogin = await lim_client.post(
                "/api/auth/login",
                json={"identifier": settings.limited_username, "password": (settings.limited_password or "").strip() or DEV_DEFAULT_LIMITED_PASSWORD},
            )
            assert relogin.status_code == 403

            # Admin re-enables the account -> resets Sarvam credit window so guest can log in again
            async with AsyncClient(transport=transport, base_url="http://test") as admin_client:
                await login_as_admin(admin_client)
                reenable = await admin_client.patch(f"/api/admin/users/{uid}", json={"is_active": True})
                assert reenable.status_code == 200
                assert reenable.json()["user"]["is_active"] is True

            async with AsyncSessionLocal() as db:
                u = await db.get(User, uid)
                assert u is not None
                assert await compute_user_sarvam_credits(db, u) == 0.0

            ok_again = await lim_client.post(
                "/api/auth/login",
                json={"identifier": settings.limited_username, "password": (settings.limited_password or "").strip() or DEV_DEFAULT_LIMITED_PASSWORD},
            )
            assert ok_again.status_code == 200
        finally:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(CreditUsageLedger).where(CreditUsageLedger.id == row_id))
                u = await db.get(User, uid)
                if u is not None:
                    u.is_active = True
                    u.sarvam_credits_reset_at = None
                    u.sarvam_credit_limit = settings.limited_sarvam_credit_limit
                await db.commit()


@pytest.mark.asyncio
async def test_demo_login_endpoint_and_locked_state():
    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login_limiter.reset_all()
        resp = await client.post("/api/auth/demo-login")
        assert resp.status_code == 200
        user_data = resp.json()["user"]
        assert user_data["access_tier"] == "limited"
        uid = user_data["id"]

        async with AsyncSessionLocal() as db:
            row = await db.get(User, uid)
            assert row is not None
            row.is_active = False
            await db.commit()
        try:
            login_limiter.reset_all()
            locked = await client.post("/api/auth/demo-login")
            assert locked.status_code == 403
        finally:
            async with AsyncSessionLocal() as db:
                row = await db.get(User, uid)
                if row is not None:
                    row.is_active = True
                    await db.commit()
