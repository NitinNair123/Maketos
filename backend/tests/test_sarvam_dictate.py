"""Unit and API tests for Sarvam Dictate (POST /v2/dictate) post-call CRM note dictation."""

import io
import wave
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.engines.dictate_engine import dictate_post_call_note, reset_dictate_cooldown
from app.main import app
from tests.auth_helpers import login_as_admin


def _tiny_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 4000)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_dictate_post_call_note_mocked_and_fallback():
    reset_dictate_cooldown()
    wav = _tiny_wav()

    # Fallback when API key is missing
    with patch.object(settings, "sarvam_api_key", ""):
        fb = await dictate_post_call_note(wav, "note.wav", language_code="auto")
        assert fb["provider"] == "local_fallback"
        assert fb["fallback_reason"] == "no_api_key"

    # Mocked 200 OK from Sarvam /v2/dictate
    fake_resp = httpx.Response(
        200,
        json={
            "text": "Follow up with Rajesh on Friday with the 14-day refund sheet.",
            "transcript": "uh follow up with rajesh on friday uh with the 14 day refund sheet",
            "corrections": [{"from": "uh ", "to": ""}],
            "language_code": "en-IN",
            "model": "dictate-v1-2026-11-11",
            "request_id": "req_dictate_123",
            "usage": {"audio_duration_s": 3.4, "words": 12},
        },
        request=httpx.Request("POST", "https://api.sarvam.ai/v2/dictate"),
    )
    mock_client = AsyncMock()
    mock_client.post.return_value = fake_resp

    with (
        patch.object(settings, "sarvam_api_key", "sk_test_mock"),
        patch("app.engines.dictate_engine.get_shared_http_client", return_value=mock_client),
    ):
        res = await dictate_post_call_note(wav, "note.wav", language_code="hinglish", vocabulary=["RankBoost Live"], context="Sales note")
        assert res["provider"] == "sarvam_dictate"
        assert "14-day refund sheet" in res["formatted_text"]
        assert res["raw_transcript"].startswith("uh follow up")
        assert len(res["corrections"]) == 1
        assert res["request_id"] == "req_dictate_123"
        call_kwargs = mock_client.post.call_args.kwargs
        assert call_kwargs["headers"]["api-subscription-key"] == "sk_test_mock"
        assert call_kwargs["data"]["language_code"] == "hi-IN"
        assert call_kwargs["data"]["mode"] == "codemix"
        import json
        assert json.loads(call_kwargs["data"]["vocabulary"]) == [{"word": "RankBoost Live"}]
        assert json.loads(call_kwargs["data"]["context"]) == {"reference": "Sales note"}


@pytest.mark.asyncio
async def test_debrief_dictate_endpoint_and_system_status():
    reset_dictate_cooldown()
    fake_dictate_result = {
        "formatted_text": "Send RankBoost Live brochure and call back Monday 10 AM.",
        "raw_transcript": "um send rankboost brochure and call back monday ten am",
        "corrections": [{"from": "um ", "to": ""}],
        "language_code": "en-IN",
        "model": "dictate-v1-2026-11-11",
        "request_id": "req_api_1",
        "provider": "sarvam_dictate",
        "latency_ms": 142,
    }
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        status = (await client.get("/api/system/status")).json()
        assert status["sarvam_models"]["dictate"] == settings.sarvam_dictate_model
        assert "dictate_requests" in status["sarvam_telemetry"]

        prods = (await client.get("/api/products")).json()
        start = await client.post(
            "/api/sessions",
            json={
                "product_id": prods[0]["id"],
                "difficulty": "medium",
                "language_style": "english",
                "voice_strategy": "silent_dev",
            },
        )
        assert start.status_code == 200
        sid = start.json()["session_id"]

        try:
            # Active call must reject debrief dictate with 409
            r_active = await client.post(
                f"/api/sessions/{sid}/debrief/dictate",
                files={"audio_file": ("note.wav", _tiny_wav(), "audio/wav")},
                data={"language_code": "auto"},
            )
            assert r_active.status_code == 409

            end_res = await client.post(f"/api/sessions/{sid}/end")
            assert end_res.status_code == 200

            with patch("app.api.sessions.dictate_post_call_note", return_value=fake_dictate_result):
                r_ok = await client.post(
                    f"/api/sessions/{sid}/debrief/dictate",
                    files={"audio_file": ("note.wav", _tiny_wav(), "audio/wav")},
                    data={"language_code": "auto"},
                )
            assert r_ok.status_code == 200
            body = r_ok.json()
            assert body["note"]["provider"] == "sarvam_dictate"
            assert "Monday 10 AM" in body["note"]["formatted_text"]
            assert len(body["dictated_notes"]) == 1

            debrief = (await client.get(f"/api/sessions/{sid}/debrief")).json()
            assert len(debrief["dictated_notes"]) == 1
            dictate_badges = [b for b in debrief["sarvam_stack_used"] if b.get("key") == "dictate"]
            assert dictate_badges and dictate_badges[0]["active"] is True
        finally:
            await client.delete(f"/api/sessions/{sid}")
