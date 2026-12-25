"""Tests for production-readiness upgrades: Argon2id, Observability/p95, Idempotency-Key & Pagination."""

import base64
import hashlib
import secrets

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth import hash_password, needs_password_rehash, verify_password
from app.main import app
from tests.auth_helpers import login_as_admin


def _legacy_pbkdf2_hash(password: str, iterations: int = 100_000) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return (
        f"pbkdf2_sha256${iterations}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(derived).decode('ascii')}"
    )


def test_argon2id_hashing_and_legacy_pbkdf2_compat():
    pw = "StrongTestPassword!123"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert needs_password_rehash(hashed) is False

    legacy = _legacy_pbkdf2_hash(pw)
    assert verify_password(pw, legacy) is True
    assert verify_password("WrongPassword", legacy) is False
    assert needs_password_rehash(legacy) is True


@pytest.mark.asyncio
async def test_observability_headers_and_latency_metrics():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        r = await client.get("/health/ready", headers={"X-Request-ID": "trace-abc-123"})
        assert r.status_code == 200
        assert r.headers.get("x-request-id") == "trace-abc-123"
        assert "app;dur=" in (r.headers.get("server-timing") or "")

        status_res = await client.get("/api/system/status")
        assert status_res.status_code == 200
        assert status_res.headers.get("x-request-id")
        metrics = status_res.json().get("latency_metrics")
        assert isinstance(metrics, dict)
        assert metrics["total_requests"] >= 1
        assert "p50_ms" in metrics and "p95_ms" in metrics and "p99_ms" in metrics


@pytest.mark.asyncio
async def test_session_idempotency_key_and_pagination():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        assert prods
        pid = prods[0]["id"]

        idem_key = f"idem-{secrets.token_hex(6)}"
        body = {
            "product_id": pid,
            "difficulty": "medium",
            "language_style": "english",
            "voice_strategy": "silent_dev",
        }
        r1 = await client.post("/api/sessions", json=body, headers={"Idempotency-Key": idem_key})
        assert r1.status_code == 200
        sid1 = r1.json()["session_id"]

        r2 = await client.post("/api/sessions", json=body, headers={"Idempotency-Key": idem_key})
        assert r2.status_code == 200
        assert r2.json()["session_id"] == sid1

        try:
            page = await client.get("/api/sessions?limit=1&offset=0")
            assert page.status_code == 200
            items = page.json()
            assert isinstance(items, list)
            assert len(items) == 1
            assert items[0]["session_id"] == sid1
        finally:
            await client.delete(f"/api/sessions/{sid1}")
