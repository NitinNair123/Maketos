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


@pytest.mark.asyncio
async def test_widget_signs_only_the_configured_agent(monkeypatch):
    from app.api import voice_agents as va
    monkeypatch.setattr(va, "_widget_limit", va.SlidingWindowRateLimiter(max_events=3, window_seconds=60))
    endpoint = "/api/voice-agents/widget/session"
    upstream = AsyncMock()
    monkeypatch.setattr(va, "get_shared_http_client", lambda: upstream)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post(endpoint)).status_code == 401
        await login_as_admin(client)
        monkeypatch.setattr(va, "coaching_granted", lambda user: False)
        assert (await client.post(endpoint)).status_code == 403
        monkeypatch.setattr(va, "coaching_granted", lambda user: True)
        monkeypatch.setattr(settings, "sarvam_widget_api_key", "")
        assert (await client.post(endpoint)).status_code == 503
        upstream.get.assert_not_called()
        monkeypatch.setattr(settings, "sarvam_widget_api_key", "test-only-secret")
        monkeypatch.setattr(settings, "sarvam_widget_version", 3)
        monkeypatch.setattr(settings, "sarvam_voice_agent_id", "coach")
        monkeypatch.setattr(settings, "sarvam_voice_agent_org_id", "org")
        monkeypatch.setattr(settings, "sarvam_voice_agent_workspace_id", "workspace")
        req = httpx.Request("GET", "https://apps.sarvam.ai/")
        body = {"reference_id":"turn", "url":"wss://apps.sarvam.ai/test", "extra":"test-only-secret"}
        upstream.get.return_value = httpx.Response(200, json=body, request=req)
        r = await client.post(endpoint, json={"agent_id":"other","version":17})
        assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
        assert set(r.json()) == {"url", "reference_id"} and "test-only-secret" not in r.text
        assert upstream.get.call_args.args[0].endswith("/apps/coach/url")
        assert upstream.get.call_args.kwargs["params"] == {"version":3,"interaction_type":"call"}
        upstream.get.return_value = httpx.Response(200, json={**body,"url":"wss://example.invalid"}, request=req)
        assert (await client.post(endpoint)).status_code == 502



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
        assert {t["name"] for t in bp["api_tools"]} == {
            "get_latest_debrief",
            "get_recommended_drill",
            "list_playbooks",
        }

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
            json={"attempt_id": "attempt_1", "state": "initiated"},
            request=httpx.Request("POST", "https://apps.sarvam.ai/api/scheduling/v1/orgs/org/workspaces/ws/outbounds"),
        )
        mock_client = AsyncMock()
        mock_client.post.return_value = fake_resp
        with (
            patch.object(settings, "sarvam_voice_agent_token", "test_token"),
            patch.object(settings, "sarvam_voice_agent_org_id", "org"),
            patch.object(settings, "sarvam_voice_agent_workspace_id", "ws"),
            patch.object(settings, "sarvam_voice_agent_version", 1),
            patch.object(settings, "sarvam_voice_agent_connection_id", "tel"),
            patch.object(settings, "sarvam_voice_agent_phone", "+910000000000"),
            patch.object(settings, "sarvam_voice_agent_id", "ag_123"),
            patch("app.engines.samvaad_agent.get_shared_http_client", return_value=mock_client),
        ):
            r2 = await client.post("/api/voice-agents/dispatch", json={"target": "+919999999999"})
            assert r2.status_code == 200
            assert r2.json()["status"] == "dispatched"
            assert r2.json()["agent_id"] == "ag_123"
            args, kwargs = mock_client.post.call_args
            assert args[0].endswith("/scheduling/v1/orgs/org/workspaces/ws/outbounds")
            assert kwargs["headers"]["Authorization"] == "Bearer test_token"
            assert kwargs["json"]["app_config"]["connection_config"]["connection_id"] == "tel"
            assert kwargs["json"]["user_config"]["user_phone_number"] == "+919999999999"


@pytest.mark.asyncio
async def test_samvaad_core_handoff_latest_debrief_and_coach_briefing():
    reset_samvaad_cooldown()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)

        # Create & end a quick silent_dev session to produce a real debrief + voice_agent_handoff
        products = (await client.get("/api/products")).json()
        assert products
        sess_res = await client.post(
            "/api/sessions",
            json={
                "product_id": products[0]["id"],
                "language_style": "hinglish",
                "difficulty": "medium",
                "voice_strategy": "silent_dev",
            },
        )
        assert sess_res.status_code == 200
        sid = sess_res.json()["session_id"]

        end_res = await client.post(f"/api/sessions/{sid}/end")
        assert end_res.status_code == 200
        debrief = end_res.json()
        assert "voice_agent_handoff" in debrief
        handoff = debrief["voice_agent_handoff"]
        assert handoff["coach_script"]
        assert set(handoff["webhook_tools"]) == {
            "get_latest_debrief",
            "get_recommended_drill",
            "list_playbooks",
        }

        # Webhook get_latest_debrief returns real debrief data
        wh_res = await client.post("/api/voice-agents/webhook", json={"tool": "get_latest_debrief"})
        assert wh_res.status_code == 200
        wh = wh_res.json()
        assert wh["action"] == "get_latest_debrief"
        assert wh["has_debrief"] is True
        assert wh["speech_summary"]

        # Studio coach-briefing (silent_dev=True -> 0 paid voice credits)
        brief_res = await client.post(
            "/api/voice-agents/coach-briefing",
            json={"language_code": "hinglish", "silent_dev": True},
        )
        assert brief_res.status_code == 200
        brief = brief_res.json()
        assert brief["coach_script"]
        assert brief["recommended_drill"]
        assert brief["use_browser_speech_fallback"] is True

        # Debrief-scoped coach-briefing
        brief_debrief = await client.post(
            "/api/voice-agents/coach-briefing",
            json={"language_code": "hi-IN", "silent_dev": True, "session_id": sid},
        )
        assert brief_debrief.status_code == 200
        assert brief_debrief.json()["session_id"] == sid
        assert brief_debrief.json()["use_browser_speech_fallback"] is True

        status = (await client.get("/api/system/status")).json()
        assert status["sarvam_telemetry"]["voice_agent_events"] >= 3
