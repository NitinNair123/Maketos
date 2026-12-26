"""Zero-credit mocked tests for the Sarvam AI Hackathon stack & 'Learn a New Skill' tutor layer."""

import json
from unittest.mock import AsyncMock, MagicMock, patch
import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from app.config import settings
from app.engines.generator_engine import generate_customer_world_state
from app.engines.languages import LANGUAGE_KEYS, get_language_spec, get_opening_greeting
from app.engines.llm_client import LLMRouter
from app.engines.skill_progression import compute_coach_whisper
from app.main import app
from tests.auth_helpers import login_as_admin
from app.voice.sarvam_provider import (
    SarvamVoiceProvider,
    _to_v3_speaker,
    _to_v4_speaker,
    emotion_to_bulbul_prosody,
)


def test_all_11_languages_registered():
    assert len(LANGUAGE_KEYS) == 12
    assert "odia" in LANGUAGE_KEYS
    assert get_language_spec("odia").bcp47 == "od-IN"
    for key in LANGUAGE_KEYS:
        spec = get_language_spec(key)
        assert spec.bcp47.endswith("-IN")
        greeting = get_opening_greeting(key, "Rajesh", "male")
        assert "Rajesh" in greeting
        assert len(greeting) > 10


def test_coach_whisper_never_leaks_secrets():
    state = generate_customer_world_state(
        product_name="RankBoost Live",
        selling_price=25000,
        verified_facts={"refund_policy": "7-day refund"},
        difficulty="hard",
        language_style="tamil",
        voice_strategy_override="silent_dev",
        seed=42,
    )
    whisper = compute_coach_whisper(state, turn_count=3)
    assert isinstance(whisper, str) and len(whisper) > 15
    for secret in (
        int(round(state.truth.true_budget)),
        int(round(state.price.hard_budget_cap)),
        int(round(state.price.initial_reservation_price)),
    ):
        assert str(secret) not in whisper.replace(",", "")


def test_bulbul_speaker_mapping():
    assert _to_v4_speaker("shubh", "hi-IN") == "kabir_hi_conversational"
    assert _to_v4_speaker("simran", "en-IN") == "simran_en_customer"
    assert _to_v4_speaker("kavya_hi_conversational", "hi-IN") == "kavya_hi_conversational"
    assert _to_v3_speaker("simran_en_customer") == "simran"
    assert _to_v3_speaker("unknown_voice") == "shubh"


def test_emotion_to_bulbul_prosody_mapping():
    irr = emotion_to_bulbul_prosody("irritated_and_impatient")
    assert irr["pace"] > 1.05 and irr["loudness"] > 1.05 and 0.55 <= irr["temperature"] <= 0.72

    mild = emotion_to_bulbul_prosody("mildly_annoyed")
    assert mild["pace"] < irr["pace"] and mild["pace"] > 1.0

    sus = emotion_to_bulbul_prosody("suspicious_and_defensive")
    assert sus["pace"] == 1.00 and sus["pitch"] < 0

    skep = emotion_to_bulbul_prosody("skeptical_and_probing")
    assert sus["pace"] < skep["pace"] <= 1.04

    conv = emotion_to_bulbul_prosody("convinced_and_engaged")
    assert conv["pace"] > 1.0 and conv["pitch"] > 0 and conv["loudness"] > 1.0

    hang = emotion_to_bulbul_prosody("done_hanging_up")
    assert hang["pace"] >= 1.1 and hang["pitch"] < 0


def test_graded_interruptions_and_mutual_exclusion():
    from app.engines.offer_parser import parse_sync_turn_signals
    from app.engines.pricing_decision import derive_emotion_from_psych, evaluate_pricing_and_gates
    from app.engines.conversation_engine import prepare_fast_speaking_turn

    # 1. Polite interrupt -> 0 patience/trust loss
    state_polite = generate_customer_world_state(
        product_name="RankBoost Live", selling_price=25000, verified_facts={}, seed=7, voice_strategy_override="silent_dev"
    )
    p0, t0 = state_polite.psych.patience_score, state_polite.psych.trust_score
    sig_polite = parse_sync_turn_signals("Sorry, quick point—we include a 7-day refund.", 25000, interrupted_customer=True)
    assert sig_polite.interruption_style == "polite"
    state_polite = evaluate_pricing_and_gates(state_polite, sig_polite)
    assert state_polite.psych.patience_score == p0
    assert state_polite.psych.trust_score == t0

    # 2. Abrupt interrupt -> noticeable patience & trust drop
    state_abrupt = generate_customer_world_state(
        product_name="RankBoost Live", selling_price=25000, verified_facts={}, seed=7, voice_strategy_override="silent_dev"
    )
    sig_abrupt = parse_sync_turn_signals("No no, listen to me, just buy now!", 25000, interrupted_customer=True)
    assert sig_abrupt.interruption_style == "abrupt"
    state_abrupt = evaluate_pricing_and_gates(state_abrupt, sig_abrupt)
    assert state_abrupt.psych.patience_score < p0
    assert state_abrupt.psych.trust_score < t0

    # 3. 12-state mood gradient
    assert derive_emotion_from_psych(50, 0, 50, "cautious") == "done_hanging_up"
    assert derive_emotion_from_psych(50, 12, 50, "cautious") == "frustrated_ready_to_end"
    assert derive_emotion_from_psych(50, 26, 50, "cautious") == "irritated_and_impatient"
    assert derive_emotion_from_psych(50, 40, 50, "cautious") == "mildly_annoyed"
    assert derive_emotion_from_psych(20, 60, 50, "cautious") == "suspicious_and_defensive"
    assert derive_emotion_from_psych(32, 60, 50, "cautious") == "skeptical_and_probing"
    assert derive_emotion_from_psych(42, 60, 40, "cautious") == "guarded_but_listening"
    assert derive_emotion_from_psych(52, 60, 50, "cautious") == "curious_and_warming_up"
    assert derive_emotion_from_psych(62, 60, 55, "cautious") == "interested_but_careful"
    assert derive_emotion_from_psych(70, 65, 65, "cautious") == "impressed_and_leaning_in"
    assert derive_emotion_from_psych(80, 70, 78, "cautious") == "convinced_and_engaged"

    # 4. Strict mutual exclusion: when customer interrupts trainee, NEVER penalize trainee for interrupting
    state_cust = generate_customer_world_state(
        product_name="RankBoost Live", selling_price=25000, verified_facts={}, seed=7, voice_strategy_override="silent_dev"
    )
    cp0, ct0 = state_cust.psych.patience_score, state_cust.psych.trust_score
    updated, sig_out, sys_prompt, _ = prepare_fast_speaking_turn(
        state=state_cust,
        conversation_history=[],
        rep_transcript="So basically our platform has twelve different modules and each module...",
        interrupted_customer=True,  # intentionally passed True to prove mutual exclusion overrides it!
        customer_interrupted_trainee=True,
    )
    assert sig_out.interrupted_customer is False
    assert updated.psych.interruption_count == 0
    assert updated.psych.patience_score == cp0
    assert updated.psych.trust_score == ct0
    assert "YOU just jumped in to cut them off" in sys_prompt


@pytest.mark.asyncio
async def test_sarvam_llm_primary_order_and_affinity():
    router = LLMRouter()
    captured: dict = {}

    async def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        resp.json = MagicMock(
            return_value={
                "choices": [{"message": {"content": "Haan, bataiye kya offer hai?"}, "finish_reason": "stop"}]
            }
        )
        return resp

    fake_client = MagicMock()
    fake_client.post = fake_post

    with (
        patch.object(settings, "llm_primary_provider", "sarvam"),
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch("app.engines.llm_client.get_shared_http_client", return_value=fake_client),
    ):
        text, provider, _ = await router.generate(
            system_prompt="You are a buyer.",
            messages=[{"role": "user", "content": "Hello"}],
            session_affinity="sess-123",
        )

    assert provider == "sarvam"
    assert text == "Haan, bataiye kya offer hai?"
    assert captured["url"] == "https://api.sarvam.ai/v2/chat/completions"
    assert captured["headers"]["x-session-affinity"] == "sess-123"
    assert captured["json"]["model"] == settings.sarvam_llm_model
    assert "reasoning_effort" not in captured["json"]


@pytest.mark.asyncio
async def test_sarvam_stt_saaras_v4_codemix_and_keyterms():
    provider = SarvamVoiceProvider()
    captured: dict = {}

    async def fake_post(url, headers=None, data=None, files=None, timeout=None):
        captured["url"] = url
        captured["data"] = data
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        resp.json = MagicMock(return_value={"transcript": "RankBoost EMI option irukka?"})
        return resp

    fake_client = MagicMock()
    fake_client.post = fake_post

    with (
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
    ):
        res = await provider.transcribe(
            b"fake-audio",
            "chunk.webm",
            language_hint="tamil",
            keyterms=["RankBoost Live", "Allen Digital"],
        )

    assert res.transcript == "RankBoost EMI option irukka?"
    assert captured["data"]["model"] == settings.sarvam_stt_model
    assert captured["data"]["language_code"] == "ta-IN"
    assert captured["data"]["mode"] == "codemix"
    assert "RankBoost Live" in captured["data"]["keyterms"]


@pytest.mark.asyncio
async def test_sarvam_tts_v4_falls_back_to_v3_on_400():
    provider = SarvamVoiceProvider()
    calls: list[dict] = []

    async def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        resp = MagicMock()
        if len(calls) == 1:
            resp.status_code = 400
            return resp
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        resp.json = MagicMock(return_value={"audios": ["YWJj"]})
        return resp

    fake_client = MagicMock()
    fake_client.post = fake_post

    with (
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", "bulbul:v4-flash"),
        patch.object(settings, "sarvam_tts_beta_model", ""),
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
    ):
        res = await provider.synthesize("Namaste!", "shubh", "hi-IN", "guarded")

    assert res.audio_base64 == "YWJj"
    assert len(calls) == 2
    assert calls[0]["model"] == "bulbul:v4-flash"
    assert calls[1]["model"] == "bulbul:v3"
    assert calls[1]["speaker"] == "shubh"


@pytest.mark.asyncio
async def test_optional_latest_tts_model_tried_first_then_falls_back():
    from app.voice import sarvam_provider as sp

    sp._tts_cooldowns.clear()
    provider = SarvamVoiceProvider()
    calls: list[dict] = []

    async def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        resp = MagicMock()
        if json["model"] == "beta-model-placeholder":
            resp.status_code = 400
            return resp
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        resp.json = MagicMock(return_value={"audios": ["YWJj"]})
        return resp

    fake_client = MagicMock()
    fake_client.post = fake_post

    with (
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", "bulbul:v4-flash"),
        patch.object(settings, "sarvam_tts_beta_model", "beta-model-placeholder"),
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
    ):
        res = await provider.synthesize("Namaste!", "shubh", "hi-IN", "guarded")

    assert res.audio_base64 == "YWJj"
    assert calls[0]["model"] == "beta-model-placeholder"
    assert "text" in calls[0] and "inputs" not in calls[0]
    assert calls[0]["output_audio_codec"] == "mp3"
    assert "temperature" not in calls[0]
    assert calls[1]["model"] == "bulbul:v4-flash"
    assert "inputs" in calls[1] and "text" not in calls[1]
    assert calls[1]["inputs"] == ["Namaste!"]


@pytest.mark.asyncio
async def test_expressive_tags_only_sent_to_latest_tts_and_clamped_to_500():
    from app.voice import sarvam_provider as sp
    from app.voice.sarvam_provider import emotion_to_expressive_tags

    sp._tts_cooldowns.clear()

    assert emotion_to_expressive_tags("frustrated_ready_to_end", allow_sound_tags=True) == "<angry>"
    assert emotion_to_expressive_tags("frustrated_ready_to_end", allow_sound_tags=False) == "<angry>"
    assert emotion_to_expressive_tags("irritated_and_impatient") == "<angry>"
    assert emotion_to_expressive_tags("mildly_annoyed") == ""
    assert emotion_to_expressive_tags("skeptical_and_probing") == ""
    assert emotion_to_expressive_tags("convinced_and_engaged") == "<happy>"
    assert emotion_to_expressive_tags("guarded_but_listening") == ""

    provider = SarvamVoiceProvider()
    calls: list[dict] = []

    async def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"json": json, "timeout": timeout})
        resp = MagicMock()
        if json["model"] == "beta-model-placeholder":
            resp.status_code = 400
            return resp
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        resp.json = MagicMock(return_value={"audios": ["YWJj"]})
        return resp

    fake_client = MagicMock()
    fake_client.post = fake_post

    long_text = "A" * 520
    with (
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", "bulbul:v4-flash"),
        patch.object(settings, "sarvam_tts_beta_model", "beta-model-placeholder"),
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
    ):
        await provider.synthesize(long_text, "shubh", "en-IN", "frustrated_ready_to_end", tts_mode="quality")

    beta_payload = calls[0]["json"]
    flash_payload = calls[1]["json"]
    assert beta_payload["text"].startswith("<angry>")
    assert "[SIGH]" not in beta_payload["text"]
    assert len(beta_payload["text"]) <= 500
    assert calls[0]["timeout"] <= 15.0
    assert not flash_payload["inputs"][0].startswith("<")
    assert "[SIGH]" not in flash_payload["inputs"][0]


@pytest.mark.asyncio
async def test_regional_session_status_and_debrief_translate():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        status_res = await client.get("/api/system/status")
        assert status_res.status_code == 200
        status_data = status_res.json()
        assert "sarvam_models" in status_data
        assert "skill_summary" in status_data
        assert len(status_data["supported_languages"]) == 12

        prods_res = await client.get("/api/products")
        assert prods_res.status_code == 200
        prod_id = prods_res.json()[0]["id"]

        start_res = await client.post(
            "/api/sessions",
            json={
                "product_id": prod_id,
                "difficulty": "easy",
                "language_style": "tamil",
                "voice_strategy": "silent_dev",
            },
        )
        assert start_res.status_code == 200
        boot = start_res.json()
        session_id = boot["session_id"]
        assert boot["self_memory_active"] is True
        assert boot["coach_whisper"]
        assert boot["pinned_voice"]["language_code"] == "ta-IN"

        # Active session translate must return 409 Conflict
        bad_tr = await client.post(
            f"/api/sessions/{session_id}/debrief/translate",
            json={"target_language_code": "ta-IN"},
        )
        assert bad_tr.status_code == 409

        # End call and translate debrief with mocked Mayura call
        end_res = await client.post(f"/api/sessions/{session_id}/end")
        assert end_res.status_code == 200

        with patch(
            "app.api.sessions.translate_for_learner",
            new=AsyncMock(side_effect=lambda **kw: f"[TA] {kw['text']}"),
        ):
            tr_res = await client.post(
                f"/api/sessions/{session_id}/debrief/translate",
                json={"target_language_code": "ta-IN"},
            )
        assert tr_res.status_code == 200
        assert tr_res.json()["target_language_code"] == "ta-IN"

        # Clean up test session
        del_res = await client.delete(f"/api/sessions/{session_id}")
        assert del_res.status_code == 200
