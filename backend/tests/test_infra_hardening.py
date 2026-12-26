"""Tests for base infrastructure hardening: SQLite WAL, /health/ready, 413 body limit, custom_voice_id pinning & cloned TTS fallback."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import settings
from app.database import AsyncSessionLocal, init_db, is_sqlite
from app.main import app
from app.models.domain import PinnedVoiceProfile
from app.voice.base import TTSResult
from app.voice.router import synthesize_pinned_customer_voice
from tests.auth_helpers import login_as_admin


@pytest.mark.asyncio
async def test_sqlite_wal_mode_active():
    await init_db()
    if not is_sqlite:
        pytest.skip("Not running on SQLite")
    async with AsyncSessionLocal() as db:
        mode = str((await db.execute(text("PRAGMA journal_mode"))).scalar_one()).lower()
        assert mode == "wal"


@pytest.mark.asyncio
async def test_health_ready_returns_journal_mode_and_uptime():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
    assert "db_journal_mode" in data
    if is_sqlite:
        assert data["db_journal_mode"] == "wal"
    assert isinstance(data["uptime_seconds"], (int, float))
    assert data["uptime_seconds"] >= 0.0


@pytest.mark.asyncio
async def test_request_body_size_limit_returns_413_on_oversized_json():
    oversized = "x" * (2 * 1024 * 1024 + 4096)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/sessions",
            content=f'{{"product_id": "{oversized}"}}'.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
    assert resp.status_code == 413
    body = resp.json()
    assert "too large" in body["detail"].lower()


@pytest.mark.asyncio
async def test_custom_voice_id_pinning_on_start_session_silent_dev(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        assert prods
        start = await client.post(
            "/api/sessions",
            json={
                "product_id": prods[0]["id"],
                "difficulty": "medium",
                "language_style": "hinglish",
                "voice_strategy": "silent_dev",
                "custom_voice_id": "svc-demo-founder-01",
            },
        )
        assert start.status_code == 200
        data = start.json()
        sid = data["session_id"]
        try:
            pinned = data["pinned_voice"]
            assert pinned["voice_id"] == "svc-demo-founder-01"
            assert pinned["voice_label"] == "Custom Cloned Voice"
            assert pinned["provider"] == "browser_fallback"
            assert data["opening_turn"]["use_browser_speech_fallback"] is True
        finally:
            await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_cloned_voice_tts_tries_content_studio_and_falls_back_to_bulbul(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-sarvam-key")
    pinned = PinnedVoiceProfile(
        provider="sarvam",
        voice_id="svc-test-clone",
        voice_label="Custom Cloned Voice",
        gender="male",
        language_code="hi-IN",
    )
    bulbul_result = TTSResult(
        audio_base64="YnVsYnVs",
        mime_type="audio/wav",
        provider="sarvam",
        voice_id="svc-test-clone",
        characters_billed=10,
        latency_ms=12,
        use_browser_speech_fallback=False,
    )

    with (
        patch(
            "app.engines.content_studio.synthesize_cloned_voice",
            new=AsyncMock(side_effect=RuntimeError("clone endpoint down")),
        ) as mock_clone,
        patch(
            "app.voice.router.sarvam_provider.synthesize",
            new=AsyncMock(return_value=bulbul_result),
        ) as mock_bulbul,
    ):
        res = await synthesize_pinned_customer_voice(
            db=None,
            text="Namaste ji",
            pinned_voice=pinned,
            emotion="neutral",
            silent_dev_override=False,
            skip_credit_log=True,
            precomputed_provider_chars=0,
        )

    assert mock_clone.await_count == 1
    assert mock_bulbul.await_count == 1
    assert res.audio_base64 == "YnVsYnVs"
    assert res.provider == "sarvam"


@pytest.mark.asyncio
async def test_system_status_includes_content_studio_and_cowork():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        status = (await client.get("/api/system/status")).json()
    assert status["sarvam_models"]["content_studio"] == "voices-clone-v1"
    assert status["sarvam_models"]["cowork"] == "cowork-mcp-v1"
    assert "content_studio_ops" in status["sarvam_telemetry"]
    assert "cowork_mcp_calls" in status["sarvam_telemetry"]
