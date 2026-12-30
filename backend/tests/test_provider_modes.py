"""Tests for PitchCraft 3.0 Lab switchable AI provider modes (zero live API calls)."""

import base64
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.database import init_db
from app.main import app
from app.providers_modes import describe_provider_mode, list_provider_modes
from app.voice import cloudflare_provider, gemini_provider
from tests.auth_helpers import login_as_admin


def test_provider_modes_describe_missing_and_configured(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "cloudflare_account_id", "")
    monkeypatch.setattr(settings, "cloudflare_api_token", "")
    monkeypatch.setattr(settings, "sarvam_api_key", "")

    modes = list_provider_modes()
    assert [m["id"] for m in modes] == [
        "gemini_all",
        "hybrid_cf_gemini",
        "gemini_sarvam_voice",
    ]
    assert modes[0]["missing_keys"] == ["GEMINI_API_KEY"]
    assert modes[1]["missing_keys"] == [
        "GEMINI_API_KEY",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_API_TOKEN",
    ]
    assert modes[2]["missing_keys"] == ["GEMINI_API_KEY", "SARVAM_API_KEY"]
    assert all(not m["ready"] for m in modes)

    monkeypatch.setattr(settings, "gemini_api_key", "g-test-key")
    monkeypatch.setattr(settings, "cloudflare_account_id", "cf-acct")
    monkeypatch.setattr(settings, "cloudflare_api_token", "cf-tok")
    monkeypatch.setattr(settings, "sarvam_api_key", "srv-key")

    for mode_id in ("gemini_all", "hybrid_cf_gemini", "gemini_sarvam_voice"):
        info = describe_provider_mode(mode_id)
        assert info["ready"] is True
        assert info["missing_keys"] == []
        # Never expose raw secret values in status metadata
        serialized = str(info)
        assert "g-test-key" not in serialized
        assert "cf-tok" not in serialized
        assert "srv-key" not in serialized


@pytest.mark.asyncio
async def test_gemini_and_cloudflare_voice_providers_mocked(monkeypatch):
    captured: list[tuple[str, dict, dict]] = []

    class FakeResp:
        def __init__(self, data: dict):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    class FakeClient:
        async def post(self, url, headers=None, json=None, timeout=None):
            captured.append((url, headers or {}, json or {}))
            if "cloudflare.com" in url:
                return FakeResp({"result": {"text": "Namaste sir, price 25 hazaar hai."}})
            if (json or {}).get("response_format", {}).get("type") == "audio":
                return FakeResp(
                    {
                        "steps": [
                            {
                                "type": "model_output",
                                "content": [
                                    {
                                        "type": "audio",
                                        "data": base64.b64encode(b"RIFFWAVE").decode("ascii"),
                                        "mime_type": "audio/wav",
                                    }
                                ],
                            }
                        ]
                    }
                )
            return FakeResp(
                {
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [{"type": "text", "text": "Hello from Gemini STT"}],
                        }
                    ]
                }
            )

    monkeypatch.setattr(settings, "gemini_api_key", "gem-key")
    monkeypatch.setattr(settings, "cloudflare_account_id", "acct-123")
    monkeypatch.setattr(settings, "cloudflare_api_token", "tok-456")
    monkeypatch.setattr(gemini_provider, "get_shared_http_client", lambda: FakeClient())
    monkeypatch.setattr(cloudflare_provider, "get_shared_http_client", lambda: FakeClient())

    g_stt = await gemini_provider.GeminiSTTProvider().transcribe(b"abc", "turn.wav", "hinglish")
    assert g_stt.provider == "gemini_transcribe"
    assert g_stt.transcript == "Hello from Gemini STT"

    g_tts = await gemini_provider.GeminiTTSProvider().synthesize("Achha, theek hai.", "Kore", "hi-IN", "guarded")
    assert g_tts.provider == "gemini_tts"
    assert g_tts.mime_type == "audio/wav"
    assert g_tts.audio_base64 is not None

    cf_stt = await cloudflare_provider.CloudflareWhisperSTTProvider().transcribe(b"abc", "turn.webm", "hinglish")
    assert cf_stt.provider == "cloudflare_whisper"
    assert "25 hazaar" in cf_stt.transcript

    assert any("v1beta/interactions" in u and h.get("x-goog-api-key") == "gem-key" for u, h, _ in captured)
    assert any("accounts/acct-123/ai/run/" in u and h.get("Authorization") == "Bearer tok-456" for u, h, _ in captured)


@pytest.mark.asyncio
async def test_session_persists_and_exposes_all_three_provider_modes(monkeypatch):
    await init_db()
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "cloudflare_account_id", "")
    monkeypatch.setattr(settings, "cloudflare_api_token", "")
    monkeypatch.setattr(settings, "sarvam_api_key", "")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        status_resp = await client.get("/api/system/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert len(status_data["provider_modes"]) == 3

        product = (await client.get("/api/products")).json()[0]
        for mode_id in ("gemini_all", "hybrid_cf_gemini", "gemini_sarvam_voice"):
            start = await client.post(
                "/api/sessions",
                json={
                    "product_id": product["id"],
                    "difficulty": "medium",
                    "language_style": "hinglish",
                    "provider_mode": mode_id,
                    "voice_strategy": "silent_dev",
                },
            )
            assert start.status_code == 200
            body = start.json()
            assert body["provider_mode"] == mode_id
            assert body["provider_mode_info"]["id"] == mode_id

            sid = body["session_id"]
            fetched = await client.get(f"/api/sessions/{sid}")
            assert fetched.status_code == 200
            assert fetched.json()["provider_mode"] == mode_id
            assert fetched.json()["provider_mode_info"]["id"] == mode_id

            await client.delete(f"/api/sessions/{sid}")
