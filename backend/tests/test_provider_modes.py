"""Tests for PitchCraft 3.0 Lab switchable AI provider modes & Live WebRTC routes (zero live API calls)."""

import base64
import json
import pytest
from httpx import ASGITransport, AsyncClient

from app import http_pool
from app.api import live_webrtc
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.engines import llm_client
from app.main import app
from app.models.entities import Customer, SimulationSession
from app.providers_modes import describe_provider_mode, list_provider_modes
from app.voice import cloudflare_provider, gemini_provider
from tests.auth_helpers import login_as_admin


def _patch_all_http_clients(monkeypatch, factory):
    """Ensure zero accidental outbound HTTP calls across all modules importing get_shared_http_client."""
    monkeypatch.setattr(http_pool, "get_shared_http_client", factory)
    monkeypatch.setattr(live_webrtc, "get_shared_http_client", factory)
    monkeypatch.setattr(llm_client, "get_shared_http_client", factory)
    monkeypatch.setattr(gemini_provider, "get_shared_http_client", factory)
    monkeypatch.setattr(cloudflare_provider, "get_shared_http_client", factory)


def test_provider_modes_describe_missing_and_configured(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "cloudflare_account_id", "")
    monkeypatch.setattr(settings, "cloudflare_api_token", "")
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "llm_primary_provider", "sarvam")
    monkeypatch.setattr(settings, "default_voice_strategy", "sarvam")

    modes = list_provider_modes()
    assert [m["id"] for m in modes] == [
        "gemini_live_webrtc",
        "gemini_duplex_webrtc",
        "gemini_sarvam_voice",
        "hybrid_cf_gemini",
    ]
    assert [m["option_number"] for m in modes] == ["A1", "A2", "B1", "B2"]
    assert [m["transport"] for m in modes] == ["webrtc", "webrtc", "cascaded", "cascaded"]
    assert "Route A" in modes[0]["route_group"]
    assert modes[0]["route_group"] == modes[1]["route_group"]
    assert "Route B" in modes[2]["route_group"]
    assert modes[2]["route_group"] == modes[3]["route_group"]

    assert modes[0]["missing_keys"] == ["GEMINI_API_KEY"]
    assert modes[1]["missing_keys"] == ["GEMINI_API_KEY"]
    assert modes[2]["missing_keys"] == ["GEMINI_API_KEY", "SARVAM_API_KEY"]
    assert modes[3]["missing_keys"] == [
        "GEMINI_API_KEY",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_API_TOKEN",
    ]
    assert all(not m["ready"] for m in modes)

    # Backwards-compatible legacy/cascaded descriptors when unconfigured
    unconf_gemini_all = describe_provider_mode("gemini_all")
    assert unconf_gemini_all["id"] == "gemini_all"
    assert unconf_gemini_all["transport"] == "cascaded"
    assert unconf_gemini_all["ready"] is False
    assert unconf_gemini_all["missing_keys"] == ["GEMINI_API_KEY"]

    unconf_legacy = describe_provider_mode("legacy")
    assert unconf_legacy["id"] == "legacy"
    assert unconf_legacy["transport"] == "cascaded"
    assert unconf_legacy["ready"] is False
    assert "SARVAM_API_KEY" in unconf_legacy["missing_keys"]

    monkeypatch.setattr(settings, "gemini_api_key", "g-test-secret-key")
    monkeypatch.setattr(settings, "cloudflare_account_id", "cf-acct-id")
    monkeypatch.setattr(settings, "cloudflare_api_token", "cf-test-secret-tok")
    monkeypatch.setattr(settings, "sarvam_api_key", "srv-test-secret-key")

    configured_modes = list_provider_modes()
    assert all(m["ready"] is True for m in configured_modes)
    assert all(m["missing_keys"] == [] for m in configured_modes)

    for mode_id in (
        "gemini_live_webrtc",
        "gemini_duplex_webrtc",
        "gemini_sarvam_voice",
        "hybrid_cf_gemini",
        "gemini_all",
        "legacy",
    ):
        info = describe_provider_mode(mode_id)
        assert info["id"] == mode_id
        assert info["ready"] is True
        assert info["missing_keys"] == []
        # Never expose raw secret values in status metadata
        serialized = json.dumps(info)
        assert "g-test-secret-key" not in serialized
        assert "cf-test-secret-tok" not in serialized
        assert "srv-test-secret-key" not in serialized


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
    _patch_all_http_clients(monkeypatch, lambda: FakeClient())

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
async def test_session_persists_all_four_modes_and_pins_webrtc_voice_without_turn0_tts(monkeypatch):
    await init_db()

    class NoNetworkAllowedClient:
        async def post(self, *args, **kwargs):
            raise AssertionError("Unexpected outbound HTTP request during session creation / Turn 0!")

    _patch_all_http_clients(monkeypatch, lambda: NoNetworkAllowedClient())
    monkeypatch.setattr(settings, "gemini_api_key", "mock-gemini-key-offline")
    monkeypatch.setattr(settings, "cloudflare_account_id", "")
    monkeypatch.setattr(settings, "cloudflare_api_token", "")
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        status_resp = await client.get("/api/system/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert [m["id"] for m in status_data["provider_modes"]] == [
            "gemini_live_webrtc",
            "gemini_duplex_webrtc",
            "gemini_sarvam_voice",
            "hybrid_cf_gemini",
        ]

        product = (await client.get("/api/products")).json()[0]
        for mode_id in (
            "gemini_live_webrtc",
            "gemini_duplex_webrtc",
            "gemini_sarvam_voice",
            "hybrid_cf_gemini",
        ):
            req_payload: dict = {
                "product_id": product["id"],
                "difficulty": "medium",
                "language_style": "hinglish",
                "provider_mode": mode_id,
            }
            # Cascaded modes use silent_dev here to prevent Turn 0 TTS calls; WebRTC modes
            # omit voice_strategy to prove Turn 0 skips external TTS naturally when GEMINI_API_KEY is set.
            if mode_id in ("gemini_sarvam_voice", "hybrid_cf_gemini"):
                req_payload["voice_strategy"] = "silent_dev"

            start = await client.post("/api/sessions", json=req_payload)
            assert start.status_code == 200
            body = start.json()
            assert body["provider_mode"] == mode_id
            assert body["provider_mode_info"]["id"] == mode_id

            if mode_id == "gemini_live_webrtc":
                assert body["pinned_voice"]["provider"] == "gemini_live"
                expected = "Achird" if body["pinned_voice"]["gender"] == "male" else "Fola"
                assert body["pinned_voice"]["voice_id"] == expected
                assert body["pinned_voice"]["voice_label"] == f"{expected} · Gemini Live WebRTC"
                assert body["opening_turn"]["audio_base64"] is None
                assert body["opening_turn"]["audio_mime_type"] == "audio/webrtc"
                assert body["opening_turn"]["use_browser_speech_fallback"] is False

            sid = body["session_id"]
            fetched = await client.get(f"/api/sessions/{sid}")
            assert fetched.status_code == 200
            fetched_body = fetched.json()
            assert fetched_body["provider_mode"] == mode_id
            assert fetched_body["provider_mode_info"]["id"] == mode_id
            if mode_id == "gemini_live_webrtc":
                assert fetched_body["pinned_voice"]["provider"] == "gemini_live"
                assert fetched_body["pinned_voice"]["voice_label"] == f"{expected} · Gemini Live WebRTC"

            await client.delete(f"/api/sessions/{sid}")


async def _saved_state(session_id):
    async with AsyncSessionLocal() as db:
        session = await db.get(SimulationSession, session_id)
        return (await db.get(Customer, session.customer_id)).world_state_json


async def _load_hidden_budget_numbers(session_id: str) -> tuple[int, int]:
    async with AsyncSessionLocal() as db:
        sim = await db.get(SimulationSession, session_id)
        assert sim is not None
        cust = await db.get(Customer, sim.customer_id)
        assert cust is not None
        ws = cust.world_state_json
        true_budget = int(round(float(ws["truth"]["true_budget"])))
        hard_cap = int(round(float(ws["price"]["hard_budget_cap"])))
        list_price = int(round(float(ws["price"]["product_selling_price"])))
        assert true_budget != list_price
        assert hard_cap != list_price
        return true_budget, hard_cap


@pytest.mark.asyncio
async def test_live_webrtc_bootstrap_live1_and_duplex1_mocked(monkeypatch):
    await init_db()
    captured_calls: list[tuple[str, dict, dict]] = []

    class FakeHttpResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    class FakeInteractionsClient:
        async def post(self, url, headers=None, json=None, timeout=None):
            captured_calls.append((url, dict(headers or {}), dict(json or {})))
            if url.endswith("/v1beta/interactions"):
                return FakeHttpResp(200, {"id": f"inter_mock_{len(captured_calls)}"})
            if "/auth_tokens" in url:
                return FakeHttpResp(
                    200,
                    {
                        "auth_token": f"auth_tokens/ephemeral_mock_{len(captured_calls)}",
                        "expires_at": "2026-12-30T23:59:59Z",
                    },
                )
            raise AssertionError(f"Unexpected URL: {url}")

    secret_key = "gem-super-secret-live-key-do-not-leak"
    _patch_all_http_clients(monkeypatch, lambda: FakeInteractionsClient())
    monkeypatch.setattr(settings, "gemini_api_key", secret_key)
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        products = (await client.get("/api/products")).json()
        product = next((p for p in products if p["selling_price"] >= 10000), products[0])

        # 1. Route A1: gemini_live_webrtc
        start_a1 = await client.post(
            "/api/sessions",
            json={
                "product_id": product["id"],
                "difficulty": "medium",
                "language_style": "hinglish",
                "provider_mode": "gemini_live_webrtc",
                "archetype_override": "quality_skeptic",
            },
        )
        assert start_a1.status_code == 200
        sid_a1 = start_a1.json()["session_id"]
        assert len(captured_calls) == 0  # Zero network calls during Turn 0

        true_budget, hard_cap = await _load_hidden_budget_numbers(sid_a1)

        boot_a1 = await client.post(f"/api/sessions/{sid_a1}/live-webrtc/bootstrap")
        assert boot_a1.status_code == 200
        assert secret_key not in boot_a1.text
        boot_a1_data = boot_a1.json()
        assert boot_a1_data["model"] == "gemini-live-1"
        assert boot_a1_data["is_duplex"] is False
        assert boot_a1_data["voice"] == start_a1.json()["pinned_voice"]["voice_id"]
        assert boot_a1_data["provider_mode"] == "gemini_live_webrtc"
        assert boot_a1_data["auth_token"].startswith("auth_tokens/")

        assert len(captured_calls) == 2
        create_url, create_headers, create_json = captured_calls[0]
        token_url, token_headers, _ = captured_calls[1]
        assert create_url.endswith("/v1beta/interactions")
        assert create_headers.get("x-goog-api-key") == secret_key
        assert create_json["model"] == "gemini-live-1"
        assert create_json["store"] is False
        assert create_json["generation_config"]["audio_config"]["silence_duration_ms"] == 100
        assert create_json["generation_config"]["audio_config"]["prefix_padding_ms"] == 120
        assert create_json["generation_config"]["thinking_level"] == "minimal"
        tool_names = [t.get("name") for t in (create_json.get("tools") or [])]
        assert "check_buyer_deal_state" in tool_names

        sys_inst = create_json["system_instruction"]
        declaration = next(t for t in create_json["tools"] if t["name"] == "check_buyer_deal_state")
        assert declaration["description"] in sys_inst
        schema = declaration["parameters"]
        assert {"action", "rep_utterance"} == set(schema["required"])
        assert set(schema["properties"]["action"]["enum"]) == {
            "discount", "negotiation", "payment", "enrollment", "purchase",
        }
        assert "latest fee" in sys_inst
        assert "budget mein fit" in sys_inst
        assert "Mandatory before any discount" in sys_inst
        assert "Do not call for a simple fee quote" in sys_inst
        assert "Give no commitment" in sys_inst
        assert "one immediate value judgment" in sys_inst
        assert "last corrected quote" in sys_inst
        assert sys_inst.index("When a fee is quoted") < sys_inst.index("Tool check_buyer_deal_state")
        assert "Skip budget disclaimers" in sys_inst
        assert "If asked about budget or pricing" not in sys_inst
        assert "drawing on one earlier detail" not in sys_inst
        assert "mandatory deal check takes priority" in sys_inst
        for hidden_num in (true_budget, hard_cap):
            assert str(hidden_num) not in sys_inst
            assert f"{hidden_num:,}" not in sys_inst

        assert token_url.endswith(f"/v1beta/interactions/{boot_a1_data['interaction_id']}/auth_tokens")
        assert token_headers.get("x-goog-api-key") == secret_key

        assert boot_a1_data["audio_transport"] == "webrtc"
        pcm = await client.post(f"/api/sessions/{sid_a1}/live-webrtc/bootstrap", json={"audio_transport": "pcm"})
        assert pcm.status_code == 200 and pcm.json()["audio_transport"] == "pcm"
        cfg = captured_calls[-2][2]
        assert cfg["generation_config"]["audio_config"] == {
            "input_stream": "audio/pcm;rate=16000", "vad_mode": "manual",
        }
        assert cfg["tools"] == create_json["tools"]
        assert cfg["store"] is False and secret_key not in pcm.text

        # 2. Route A2: gemini_duplex_webrtc
        captured_calls.clear()
        start_a2 = await client.post(
            "/api/sessions",
            json={
                "product_id": product["id"],
                "difficulty": "medium",
                "language_style": "hinglish",
                "provider_mode": "gemini_duplex_webrtc",
                "archetype_override": "quality_skeptic",
            },
        )
        assert start_a2.status_code == 200
        sid_a2 = start_a2.json()["session_id"]

        first_turn = await client.post(f"/api/sessions/{sid_a2}/live-webrtc/sync-turn", json={
            "speaker": "trainee", "transcript": "Namaste, this is Anil from the training team.",
        })
        assert first_turn.status_code == 200
        boot_a2 = await client.post(f"/api/sessions/{sid_a2}/live-webrtc/bootstrap", json={"audio_transport": "pcm"})
        assert boot_a2.json()["audio_transport"] == "webrtc"
        assert boot_a2.status_code == 200
        assert secret_key not in boot_a2.text
        boot_a2_data = boot_a2.json()
        assert boot_a2_data["model"] == "gemini-live-duplex-1"
        assert boot_a2_data["language"] == "en-US"
        assert boot_a2_data["is_duplex"] is True
        assert boot_a2_data["provider_mode"] == "gemini_duplex_webrtc"
        assert boot_a2_data["auth_token"].startswith("auth_tokens/")

        assert len(captured_calls) == 2
        _, _, duplex_json = captured_calls[0]
        assert duplex_json["model"] == "gemini-live-duplex-1"
        assert duplex_json["store"] is False
        assert "audio_config" not in duplex_json["generation_config"]
        assert duplex_json["input_mode"] == "silent"
        intro, dialogue = duplex_json["input"][0]["text"].split("\n", 1)
        assert "same phone call between you and me" in intro
        quotes = json.loads(dialogue)
        assert set(quotes[0]) == {"You said"}
        assert quotes[-1] == {"I said": "Namaste, this is Anil from the training team."}
        assert "Address them directly" in duplex_json["system_instruction"]
        assert "Skip greetings" in duplex_json["system_instruction"]
        assert duplex_json["generation_config"]["thinking_level"] == "low"
        assert duplex_json["generation_config"]["speech_config"][0]["language"] == "en-US"

        await client.delete(f"/api/sessions/{sid_a1}")
        await client.delete(f"/api/sessions/{sid_a2}")


@pytest.mark.asyncio
async def test_live_webrtc_tool_call_sync_turns_and_debrief(monkeypatch):
    await init_db()

    class NoNetworkAllowedClient:
        async def post(self, *args, **kwargs):
            raise AssertionError("Unexpected outbound HTTP call in offline tool-call/sync-turn/debrief test!")

    _patch_all_http_clients(monkeypatch, lambda: NoNetworkAllowedClient())
    monkeypatch.setattr(settings, "gemini_api_key", "mock-gemini-key-offline")
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "cloudflare_account_id", "")
    monkeypatch.setattr(settings, "cloudflare_api_token", "")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        products = (await client.get("/api/products")).json()
        # Pick a product where quality_skeptic hard_budget_cap (1.35x) is distinct from ₹25,000
        product = next((p for p in products if int(round(p["selling_price"] * 1.35)) != 25000), products[0])

        start = await client.post(
            "/api/sessions",
            json={
                "product_id": product["id"],
                "difficulty": "medium",
                "language_style": "hinglish",
                "provider_mode": "gemini_live_webrtc",
                "archetype_override": "quality_skeptic",
            },
        )
        assert start.status_code == 200
        sid = start.json()["session_id"]
        true_budget, hard_cap = await _load_hidden_budget_numbers(sid)

        # Clear gemini_api_key so background rubric + end debrief run via deterministic local fallback (0 HTTP calls)
        monkeypatch.setattr(settings, "gemini_api_key", "")

        before = await _saved_state(sid)
        # 1. Tool-call gate check on Turn 1: Close Gate must be locked and leak zero hidden ceilings
        tool_resp = await client.post(
            f"/api/sessions/{sid}/live-webrtc/tool-call",
            json={
                "call_id": "fc_turn1_close",
                "name": "check_buyer_deal_state",
                "arguments": {"rep_utterance": "Pay ₹25,000 and enroll right now!"},
            },
        )
        assert tool_resp.status_code == 200
        tool_body = tool_resp.json()
        assert tool_body["call_id"] == "fc_turn1_close"
        assert tool_body["name"] == "check_buyer_deal_state"
        assert tool_body["result"]["can_agree_to_buy_now"] is False

        assert await _saved_state(sid) == before
        serialized_tool = json.dumps(tool_body)
        for hidden_num in (true_budget, hard_cap):
            assert str(hidden_num) not in serialized_tool
            assert f"{hidden_num:,}" not in serialized_tool

        # 2. Sync trainee turn (Turn 1) + customer turn (Turn 2)
        sync_rep = await client.post(
            f"/api/sessions/{sid}/live-webrtc/sync-turn",
            json={
                "event_id": "connection:1",
                "speaker": "trainee",
                "transcript": "Namaste! Before talking numbers, what specific outcome matters most to you right now?",
                "interrupted": False,
                "latency_ms": 145,
            },
        )
        assert sync_rep.status_code == 200
        replay = await client.post(sync_rep.request.url, json=json.loads(sync_rep.request.content))
        assert replay.status_code == 200 and replay.json()["turn_index"] == 1
        sync_rep_data = sync_rep.json()
        assert sync_rep_data["turn_index"] == 1
        assert sync_rep_data["speaker"] == "trainee"
        assert sync_rep_data["provider_mode"] == "gemini_live_webrtc"
        assert sync_rep_data["actual_providers"] == {
            "brain": "gemini_live",
            "stt": "webrtc_native",
            "tts": "webrtc_native",
        }

        sync_cust = await client.post(
            f"/api/sessions/{sid}/live-webrtc/sync-turn",
            json={
                "speaker": "customer",
                "transcript": "Mujhe bas concrete proof aur regular mentor support ka assurance chahiye.",
                "interrupted": False,
                "latency_ms": 260,
            },
        )
        assert sync_cust.status_code == 200
        sync_cust_data = sync_cust.json()
        assert sync_cust_data["turn_index"] == 2
        assert sync_cust_data["speaker"] == "customer"
        assert sync_cust_data["provider_mode"] == "gemini_live_webrtc"
        assert sync_cust_data["actual_providers"] == {
            "brain": "gemini_live",
            "stt": "webrtc_native",
            "tts": "webrtc_native",
        }

        # 3. Verify GET /api/sessions/{sid} persisted Turn 0, Turn 1, Turn 2
        session_get = await client.get(f"/api/sessions/{sid}")
        assert session_get.status_code == 200
        turns = session_get.json()["turns"]
        assert [t["turn_index"] for t in turns] == [0, 1, 2]
        assert [t["speaker"] for t in turns] == ["customer", "trainee", "customer"]

        # 4. Verify POST /api/sessions/{sid}/end builds a valid debrief with provider_mode == "gemini_live_webrtc"
        end_resp = await client.post(f"/api/sessions/{sid}/end")
        assert end_resp.status_code == 200
        debrief = end_resp.json()
        assert debrief["provider_mode"] == "gemini_live_webrtc"
        assert debrief["provider_mode_info"]["id"] == "gemini_live_webrtc"
        assert "behind_the_curtain" in debrief
        assert "methodology_scorecard" in debrief

        closed = await client.post(tool_resp.request.url, json=json.loads(tool_resp.request.content))
        assert closed.status_code == 409
        await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_interrupted_buyer_and_sticky_transport_switch(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        product = (await client.get("/api/products")).json()[0]
        start = await client.post("/api/sessions", json={
            "product_id": product["id"], "language_style": "hinglish", "difficulty": "medium",
            "provider_mode": "gemini_duplex_webrtc", "voice_strategy": "silent_dev",
        })
        sid = start.json()["session_id"]
        url = f"/api/sessions/{sid}/live-webrtc"
        cut = await client.post(url + "/sync-turn", json={
            "speaker": "customer", "transcript": "Goodbye", "interrupted": True,
            "event_id": "buyer:1",
        })
        assert cut.status_code == 200
        assert not cut.json()["call_ended"] and cut.json()["transcript"].endswith("…")
        monkeypatch.setattr(settings, "sarvam_api_key", "offline-key")
        changed = (await client.post(url + "/fallback")).json()
        assert changed["provider_mode_info"]["id"] == "gemini_sarvam_voice"
        assert changed["pinned_voice"]["provider"] == "sarvam"
        assert (await client.post(url + "/fallback")).json() == changed
        saved = await _saved_state(sid)
        assert saved["pinned_voice"] == changed["pinned_voice"]
        assert saved["provider_mode"] == "gemini_sarvam_voice"
        assert (await client.post(url + "/sync-turn", json={
            "speaker": "trainee", "transcript": "Late packet",
        })).status_code == 409
        await client.delete(f"/api/sessions/{sid}")


def test_live_provider_backoff_is_scoped_and_expires(monkeypatch):
    from fastapi import HTTPException
    from app.api import live_webrtc

    monkeypatch.setattr(live_webrtc, "_retry_at", {})
    clock = [10.0]
    monkeypatch.setattr(live_webrtc.time, "monotonic", lambda: clock[0])
    with pytest.raises(HTTPException) as first:
        live_webrtc._respect_live_backoff("live", "6663")
    assert first.value.status_code == 429
    assert first.value.headers["Retry-After"] == "6663"
    clock[0] += 1
    live_webrtc._respect_live_backoff("duplex")
    with pytest.raises(HTTPException) as again:
        live_webrtc._respect_live_backoff("live")
    assert again.value.headers["Retry-After"] == "6662"
    clock[0] += 6662
    live_webrtc._respect_live_backoff("live")
    assert not live_webrtc._retry_at
    with pytest.raises(HTTPException) as bad:
        live_webrtc._respect_live_backoff("live", "bad value")
    assert bad.value.headers["Retry-After"] == "20"


@pytest.mark.asyncio
async def test_live_conflicting_callback_requests_clarification_before_booking(monkeypatch):
    await init_db()
    for key in ("gemini_api_key", "sarvam_api_key", "groq_api_key", "cloudflare_account_id"):
        monkeypatch.setattr(settings, key, "")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        product = (await client.get("/api/products")).json()[0]
        start = await client.post("/api/sessions", json={
            "product_id": product["id"], "language_style": "hinglish", "difficulty": "medium",
            "provider_mode": "gemini_live_webrtc", "voice_strategy": "silent_dev",
        })
        sid = start.json()["session_id"]

        async def say(speaker, text):
            resp = await client.post(f"/api/sessions/{sid}/live-webrtc/sync-turn",
                                     json={"speaker": speaker, "transcript": text})
            assert resp.status_code == 200
            return resp.json()

        offer = "Okay, can I call you back tomorrow evening 5:00 baje?"
        await say("trainee", offer)
        unclear = await say("customer", "Haan, theek hai. Kal paanch baje mock analysis rehta hai.")
        assert not unclear["call_ended"]
        assert "Callback unclear" in unclear["coach_whisper"]
        await say("trainee", "Toh kal shaam paanch baje call karoon?")
        clear = await say("customer", "Haan, subidha rahegi, tab baat karte hain.")
        assert clear["call_ended"] and clear["outcome"] == "deferred_followup"
        await client.delete(f"/api/sessions/{sid}")
