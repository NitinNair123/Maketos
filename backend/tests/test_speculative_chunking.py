"""Tests for ChatGPT Voice Mode-style Speculative Input Chunking & Pre-Warming (/turn/speculate + /turn/stream)."""

import asyncio
import json
import pytest
from httpx import ASGITransport, AsyncClient
from app.database import init_db
from app.engines.llm_client import llm_router
from app.engines.speculator import speculator
from app.main import app
from tests.auth_helpers import login_as_admin


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = None
    cur_data: list[str] = []
    for line in raw_body.splitlines():
        if line.startswith("event:"):
            cur_event = line[6:].strip()
        elif line.startswith("data:"):
            cur_data.append(line[5:].strip())
        elif line == "" and cur_event is not None:
            events.append((cur_event, json.loads("\n".join(cur_data))))
            cur_event = None
            cur_data = []
    if cur_event is not None and cur_data:
        events.append((cur_event, json.loads("\n".join(cur_data))))
    return events


@pytest.mark.asyncio
async def test_speculate_hit_zero_tts_and_instant_attach(monkeypatch):
    await init_db()

    stream_calls = 0
    tts_calls_during_spec = 0
    speculating_phase = True

    async def fake_stream(system_prompt, messages, max_tokens=180, temperature=0.65, model_override=None, **_kw):
        nonlocal stream_calls
        stream_calls += 1
        for piece in ["Haan, bilkul sahi pucha aapne. ", "Online batch mein personal doubts kaise solve honge?"]:
            await asyncio.sleep(0.01)
            yield piece, "local_rule_fallback"

    async def fake_generate(system_prompt, messages, json_mode=False, max_tokens=240, temperature=0.65, **_kw):
        return llm_router._offline_fallback(system_prompt, messages, json_mode), "local_rule_fallback", 2

    from app.api import sessions as sessions_mod
    real_synth = sessions_mod.synthesize_pinned_customer_voice

    async def tracked_synth(*args, **kwargs):
        nonlocal tts_calls_during_spec
        if speculating_phase:
            tts_calls_during_spec += 1
        return await real_synth(*args, **kwargs)

    monkeypatch.setattr(llm_router, "generate_stream", fake_stream)
    monkeypatch.setattr(llm_router, "generate", fake_generate)
    monkeypatch.setattr(sessions_mod, "synthesize_pinned_customer_voice", tracked_synth)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        jee_id = prods[0]["id"]

        speculating_phase = False
        start = await client.post(
            "/api/sessions",
            json={
                "product_id": jee_id,
                "difficulty": "medium",
                "language_style": "hinglish",
                "voice_strategy": "silent_dev",
                "archetype_override": "quality_skeptic",
            },
        )
        sid = start.json()["session_id"]

        # 1. Micro-pause with >= 4 words triggers speculation (0 TTS, 0 DB writes!)
        speculating_phase = True
        spec_resp = await client.post(
            f"/api/sessions/{sid}/turn/speculate",
            json={
                "utterance_id": "utt-1",
                "partial_transcript": "What is your biggest concern with online coaching right now",
                "is_micro_pause": True,
            },
        )
        assert spec_resp.status_code == 200
        assert spec_resp.json()["status"] == "prewarming"

        # Let pre-warm stream complete in background
        await asyncio.sleep(0.08)
        assert tts_calls_during_spec == 0
        assert stream_calls == 1

        # Verify DB was NOT mutated during speculation (still only turn 0!)
        sess_before = (await client.get(f"/api/sessions/{sid}")).json()
        assert len(sess_before["turns"]) == 1

        # 2. Final /turn/stream with matching utterance_id + punctuation -> SPECULATIVE HIT!
        speculating_phase = False
        stream_resp = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={
                "utterance_id": "utt-1",
                "transcript": "What is your biggest concern with online coaching right now?",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert stream_resp.status_code == 200
        events = _parse_sse_events(stream_resp.text)
        done_evt = events[-1][1]
        assert done_evt["speculative_hit"] is True
        assert stream_calls == 1  # Reused pre-warmed stream without a 2nd LLM call!
        assert "personal doubts" in done_evt["customer_turn"]["transcript"]

        await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_speculate_miss_cancels_stale_and_rolling_buffer_fallback(monkeypatch):
    await init_db()

    async def slow_stream(system_prompt, messages, max_tokens=180, temperature=0.65, model_override=None, **_kw):
        last_user = messages[-1]["content"]
        if "20,000" in last_user:
            yield "₹20,000 sounds interesting, tell me more.", "local_rule_fallback"
        else:
            await asyncio.sleep(0.05)
            yield "Stale speculative reply that must be discarded.", "local_rule_fallback"

    async def fake_generate(system_prompt, messages, json_mode=False, max_tokens=240, temperature=0.65, **_kw):
        return llm_router._offline_fallback(system_prompt, messages, json_mode), "local_rule_fallback", 2

    monkeypatch.setattr(llm_router, "generate_stream", slow_stream)
    monkeypatch.setattr(llm_router, "generate", fake_generate)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        jee_id = prods[0]["id"]

        start = await client.post(
            "/api/sessions",
            json={
                "product_id": jee_id,
                "difficulty": "medium",
                "language_style": "english",
                "voice_strategy": "silent_dev",
            },
        )
        sid = start.json()["session_id"]

        # 1. Start speculation on initial phrase
        r1 = await client.post(
            f"/api/sessions/{sid}/turn/speculate",
            json={
                "utterance_id": "utt-miss",
                "partial_transcript": "Hi I wanted to ask about your study schedule",
                "is_micro_pause": True,
            },
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "prewarming"

        # 2. Trainee keeps talking and changes sentence -> MISS must cancel stale slot and run fresh!
        miss_resp = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={
                "utterance_id": "utt-miss",
                "transcript": "Actually forget that, I can offer ₹20,000 today!",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert miss_resp.status_code == 200
        miss_events = _parse_sse_events(miss_resp.text)
        miss_done = miss_events[-1][1]
        assert miss_done["speculative_hit"] is False
        assert "Stale speculative" not in miss_done["customer_turn"]["transcript"]
        assert "20,000" in miss_done["customer_turn"]["transcript"]

        # 3. Rolling buffer fallback: buffer via /speculate (is_micro_pause=false), submit /turn/stream with empty transcript
        buf_resp = await client.post(
            f"/api/sessions/{sid}/turn/speculate",
            data={
                "utterance_id": "utt-buf",
                "partial_transcript": "Can we do ₹20,000 with 14-day refund",
                "is_micro_pause": "false",
            },
        )
        assert buf_resp.status_code == 200
        assert buf_resp.json()["status"] == "buffered"

        use_buf_resp = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={
                "utterance_id": "utt-buf",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert use_buf_resp.status_code == 200
        buf_events = _parse_sse_events(use_buf_resp.text)
        assert buf_events[0][1]["transcript"] == "Can we do ₹20,000 with 14-day refund"

        await client.delete(f"/api/sessions/{sid}")
        # Ensure cleanup removed all slots
        assert speculator.get_rolling_transcript(sid, "utt-buf") is None


@pytest.mark.asyncio
async def test_prewarming_respects_buyer_route_and_response_size(monkeypatch):
    from types import SimpleNamespace
    from app.engines.offer_parser import SyncTurnSignals
    from app.engines.speculator import SpeculatorRegistry
    calls = []

    async def stream(**kwargs):
        calls.append(kwargs)
        yield "ठीक है", "gemini"

    monkeypatch.setattr(llm_router, "generate_stream", stream)
    registry = SpeculatorRegistry()
    state = SimpleNamespace(psych=SimpleNamespace(verbosity="blunt_short"),
                            provider_mode="gemini_sarvam_voice")
    state.model_copy = lambda **kwargs: state
    slot = registry.start_speculation("one", "a", "hello there from me", state, SyncTurnSignals(), "", [])
    assert [item async for item in slot.iter_tokens()] == [("ठीक है", "gemini")]
    assert calls[0]["provider_order_override"][:2] == ["gemini", "sarvam"]
    assert calls[0]["max_tokens"] == 85
    registry.shutdown()
