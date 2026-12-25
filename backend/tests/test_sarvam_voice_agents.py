"""Unit and API tests for Sarvam Voice Agents (Samvaad) blueprint, HMAC webhook & dispatch."""

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.engines.samvaad_agent import reset_samvaad_cooldown, verify_samvaad_signature
from app.main import app
from tests.auth_helpers import login_as_admin


def test_samvaad_hmac_signature_verification():
    body = b'{"tool":"get_recommended_drill"}'
    with patch.object(settings, "sarvam_voice_agent_webhook_secret", "top-secret-hmac"):
        valid = hmac.new(b"top-secret-hmac", body, hashlib.sha256).hexdigest()
        assert verify_samvaad_signature(body, valid) is True
        assert verify_samvaad_signature(body, f"sha256={valid}") is True
        assert verify_samvaad_signature(body, "bad-sig") is False
        assert verify_samvaad_signature(body, None) is False

    with patch.object(settings, "sarvam_voice_agent_webhook_secret", ""):
        assert verify_samvaad_signature(body, None) is True


@pytest.mark.asyncio
async def test_samvaad_blueprint_webhook_and_system_status():
    reset_samvaad_cooldown()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)

        bp_res = await client.get("/api/voice-agents/blueprint")
        assert bp_res.status_code == 200
        bp = bp_res.json()["blueprint"]
        assert bp["platform"] == "sarvam_voice_agents"
        assert {t["name"] for t in bp["api_tools"]} == {"get_recommended_drill", "list_playbooks"}

        # Webhook HMAC check
        raw = json.dumps({"tool": "get_recommended_drill"}).encode("utf-8")
        with patch.object(settings, "sarvam_voice_agent_webhook_secret", "whsec_test"):
            r_bad = await client.post(
                "/api/voice-agents/webhook",
                content=raw,
                headers={"Content-Type": "application/json", "X-Sarvam-Signature": "wrong"},
            )
            assert r_bad.status_code == 401

            good_sig = hmac.new(b"whsec_test", raw, hashlib.sha256).hexdigest()
            r_ok = await client.post(
                "/api/voice-agents/webhook",
                content=raw,
                headers={"Content-Type": "application/json", "X-Sarvam-Signature": f"sha256={good_sig}"},
            )
            assert r_ok.status_code == 200
            assert r_ok.json()["action"] == "get_recommended_drill"
            assert "speech_summary" in r_ok.json()

        r_pb = await client.post("/api/voice-agents/webhook", json={"tool": "list_playbooks"})
        assert r_pb.status_code == 200
        assert len(r_pb.json()["playbooks"]) >= 1

        r_start = await client.post("/api/voice-agents/webhook", json={"event": "on_start"})
        assert r_start.status_code == 200
        assert r_start.json()["action"] == "on_start"

        status = (await client.get("/api/system/status")).json()
        assert "voice_agents" in status["sarvam_models"]
        assert status["sarvam_telemetry"]["voice_agent_events"] >= 1


@pytest.mark.asyncio
async def test_samvaad_dispatch_blueprint_ready_and_mocked():
    reset_samvaad_cooldown()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)

        with patch.object(settings, "sarvam_voice_agent_id", ""):
            r1 = await client.post("/api/voice-agents/dispatch", json={"target": "web_coach"})
            assert r1.status_code == 200
            assert r1.json()["status"] == "blueprint_ready"

        fake_resp = httpx.Response(
            200,
            json={"session_id": "samvaad_sess_1", "state": "initiated"},
            request=httpx.Request("POST", "https://apps.sarvam.ai/api/agents/ag_123/sessions"),
        )
        mock_client = AsyncMock()
        mock_client.post.return_value = fake_resp
        with (
            patch.object(settings, "sarvam_api_key", "sk_test_mock"),
            patch.object(settings, "sarvam_voice_agent_id", "ag_123"),
            patch("app.engines.samvaad_agent.get_shared_http_client", return_value=mock_client),
        ):
            r2 = await client.post("/api/voice-agents/dispatch", json={"target": "+919999999999"})
            assert r2.status_code == 200
            assert r2.json()["status"] == "dispatched"
            assert r2.json()["agent_id"] == "ag_123"
