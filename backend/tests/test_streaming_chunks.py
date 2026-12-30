"""Unit & E2E tests for Sentence-Level LLM + TTS Streaming (Chunking) via SSE /turn/stream."""

import json
import pytest
from httpx import ASGITransport, AsyncClient
from app.database import init_db
from app.engines.conversation_engine import SentenceChunker, sanitize_streamed_chunk
from app.engines.generator_engine import generate_customer_world_state
from app.engines.llm_client import llm_router
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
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


def test_sentence_chunker_boundaries_and_clause_flush():
    chunker = SentenceChunker(clause_min_words=7)
    out: list[str] = []
    tokens = [
        "Dekhiye, ",
        "₹25,000 ",
        "thoda ",
        "zyada ",
        "lag ",
        "raha ",
        "hai. ",
        "Online ",
        "batch ",
        "mein ",
        "personal ",
        "doubts ",
        "kaise ",
        "solve ",
        "honge?",
    ]
    for tok in tokens:
        out.extend(chunker.feed(tok))
    tail = chunker.flush()
    if tail:
        out.append(tail)

    assert len(out) == 2
    assert out[0] == "Dekhiye, ₹25,000 thoda zyada lag raha hai."
    assert out[1] == "Online batch mein personal doubts kaise solve honge?"

    # Long clause with comma >= 7 words flushes early for fast first-chunk audio
    c2 = SentenceChunker(clause_min_words=7)
    early = c2.feed("Honestly I have been comparing three different platforms this week, ")
    assert len(early) == 1
    assert early[0].endswith(",")


@pytest.mark.asyncio
async def test_rejected_tokens_never_reach_captions(monkeypatch):
    await init_db()

    async def unsafe_stream(**kwargs):
        for part in ("That helps. ", "My cognitive_", "load is high. ", "More internal data."):
            yield part, "test_provider"

    monkeypatch.setattr(llm_router, "generate_stream", unsafe_stream)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        product = (await client.get("/api/products")).json()[0]
        start = await client.post("/api/sessions", json={
            "product_id": product["id"], "difficulty": "medium",
            "language_style": "english", "voice_strategy": "silent_dev",
        })
        sid = start.json()["session_id"]
        response = await client.post(f"/api/sessions/{sid}/turn/stream", data={
            "transcript": "We provide lesson recordings every Saturday.",
            "silent_dev": "true", "sync_rubric_for_test": "true",
        })
        events = _parse_sse_events(response.text)
        captions = "".join(d["delta"] for name, d in events if name == "text_delta")
        spoken = " ".join(d["text"] for name, d in events if name == "audio_chunk")
        final = next(d for name, d in events if name == "done")
        assert "cognitive_" not in captions and "More internal" not in captions
        assert captions.startswith("That helps.")
        assert captions == spoken == final["customer_turn"]["transcript"]
        await client.delete(f"/api/sessions/{sid}")


def test_sanitize_streamed_chunk_blocks_secrets_and_meta():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="bargain_hunter",
        voice_strategy_override="silent_dev",
        seed=55,
    )
    state.price.hard_budget_cap = 27891.0
    state.truth.true_budget = 27891.0

    clean0, leaked0 = sanitize_streamed_chunk("Customer: *sighs* Haan boliye, kya offer hai?", state, is_first_chunk=True)
    assert leaked0 is False
    assert clean0 == "Haan boliye, kya offer hai?"

    clean1, leaked1 = sanitize_streamed_chunk("My hard_budget_cap is 27891 rupees.", state, is_first_chunk=False)
    assert leaked1 is True
    assert "27891" not in clean1 and "hard_budget_cap" not in clean1


@pytest.mark.asyncio
@pytest.mark.parametrize("language, offer, pieces, expected", [
    ("english", "Would tomorrow at 6 pm work for a short call?", ["Tomorrow at 6 pm works, ", "but what's the actual fee?"], "Tomorrow at 6 pm works."),
    ("hindi", "क्या मैं कल फोन करूँ?", ["ठीक है, ", "लेकिन फीस कितनी है?"], "ठीक है."),
])
async def test_callback_acceptance_is_consistent_in_stream_and_audio(monkeypatch, language, offer, pieces, expected):
    await init_db()

    async def fake_stream(*args, **kwargs):
        for piece in pieces:
            yield piece, "test_provider"

    monkeypatch.setattr(llm_router, "generate_stream", fake_stream)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        products = (await client.get("/api/products")).json()
        session = await client.post("/api/sessions", json={
            "product_id": products[0]["id"], "difficulty": "medium",
            "language_style": language, "voice_strategy": "silent_dev",
        })
        sid = session.json()["session_id"]
        response = await client.post(f"/api/sessions/{sid}/turn/stream", data={
            "transcript": offer,
            "silent_dev": "true", "sync_rubric_for_test": "true",
        })
        assert response.status_code == 200
        events = _parse_sse_events(response.text)
        text = "".join(d["delta"] for name, d in events if name == "text_delta")
        audio = " ".join(d["text"] for name, d in events if name == "audio_chunk")
        done = next(d for name, d in events if name == "done")
        assert text == expected
        assert audio == text
        assert done["customer_turn"]["transcript"] == text
        if language == "english":
            assert done["call_ended"] and done["outcome"] == "deferred_followup"
            follow = await client.post(f"/api/cowork/sessions/{sid}/action",
                                       json={"instruction": "Schedule what we agreed"})
            assert follow.status_code == 200, follow.text
            assert "06:00 PM" in follow.json()["body"]
            assert follow.json()["buyer_notified"] is False


@pytest.mark.asyncio
async def test_turn_stream_sse_emits_trainee_deltas_chunks_and_done(monkeypatch):
    await init_db()

    async def fake_stream(system_prompt, messages, max_tokens=180, temperature=0.65, model_override=None, **_kw):
        pieces = [
            "Refund policy toh theek hai, ",
            "par ₹25,000 thoda zyada lag raha hai. ",
            "Koi live mentor demo milega pehle?",
        ]
        for p in pieces:
            yield p, "local_rule_fallback"

    async def fake_generate(system_prompt, messages, json_mode=False, max_tokens=240, temperature=0.65, **_kw):
        return llm_router._offline_fallback(system_prompt, messages, json_mode), "local_rule_fallback", 3

    monkeypatch.setattr(llm_router, "generate_stream", fake_stream)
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
                "language_style": "hinglish",
                "voice_strategy": "silent_dev",
                "archetype_override": "quality_skeptic",
            },
        )
        assert start.status_code == 200
        sid = start.json()["session_id"]
        pinned_id = start.json()["pinned_voice"]["voice_id"]

        resp = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={
                "transcript": "We have 45-student live batches and a 14-day refund at ₹25,000.",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

        events = _parse_sse_events(resp.text)
        names = [e[0] for e in events]
        assert names[0] == "trainee_turn"
        assert "text_delta" in names
        assert names.count("audio_chunk") >= 2
        assert names[-1] == "done"

        trainee_evt = next(d for n, d in events if n == "trainee_turn")
        assert trainee_evt["turn_index"] == 1
        assert trainee_evt["detected_price_offer"] == 25000.0

        audio_evts = [d for n, d in events if n == "audio_chunk"]
        assert [a["chunk_index"] for a in audio_evts] == list(range(len(audio_evts)))
        assert all(a["use_browser_speech_fallback"] is True for a in audio_evts)
        assert all(a["voice_provider_used"] == "browser_fallback" for a in audio_evts)

        done_evt = events[-1][1]
        assert done_evt["customer_turn"]["turn_index"] == 2
        assert done_evt["customer_turn"]["pinned_voice_id"] == pinned_id
        assert done_evt["customer_turn"]["ttfa_ms"] >= 0
        assert "live mentor demo" in done_evt["customer_turn"]["transcript"]

        # Verify persisted turns in DB
        sess_state = (await client.get(f"/api/sessions/{sid}")).json()
        assert len(sess_state["turns"]) == 3

        # End session -> subsequent /turn/stream must return 400
        await client.post(f"/api/sessions/{sid}/end")
        ended_resp = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={"transcript": "Are you still there?", "silent_dev": "true"},
        )
        assert ended_resp.status_code == 400

        await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_turn_stream_preserves_overlapping_background_rubric_updates(monkeypatch):
    """Regression test for #58: slow Turn 1 rubric job committing during Turn 2's /turn/stream must NOT be lost!"""
    import asyncio
    from app.api import sessions as sessions_mod
    from app.engines.conversation_engine import RubricDeltaResult

    await init_db()

    turn_num = 0

    async def fake_stream(system_prompt, messages, max_tokens=180, temperature=0.65, model_override=None, **_kw):
        nonlocal turn_num
        turn_num += 1
        if turn_num == 2:
            # Delay Turn 2 streaming so Turn 1's slow background rubric job commits MID-STREAM!
            await asyncio.sleep(0.18)
        yield "Got it, tell me more about your support.", "local_rule_fallback"

    async def fake_generate(system_prompt, messages, json_mode=False, max_tokens=240, temperature=0.65, **_kw):
        return llm_router._offline_fallback(system_prompt, messages, json_mode), "local_rule_fallback", 2

    async def slow_rubric_delta(state, rep_transcript, customer_reply):
        await asyncio.sleep(0.06)
        if "biggest concern" in rep_transcript.lower():
            resolved = [state.truth.unresolved_misconceptions[0]] if state.truth.unresolved_misconceptions else []
            return RubricDeltaResult(
                tags=["asked_relevant_discovery_question", "addressed_misconception_with_proof"],
                resolved_misconceptions=resolved,
                new_customer_claim=None,
                approval_satisfied=False,
                new_self_fact="Son is in Class 12 CBSE",
            )
        return RubricDeltaResult(tags=[], resolved_misconceptions=[], new_customer_claim=None, approval_satisfied=False)

    monkeypatch.setattr(llm_router, "generate_stream", fake_stream)
    monkeypatch.setattr(llm_router, "generate", fake_generate)
    monkeypatch.setattr(sessions_mod, "evaluate_rubric_delta", slow_rubric_delta)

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
                "archetype_override": "quality_skeptic",
            },
        )
        sid = start.json()["session_id"]

        # Turn 1 (async rubric enabled — will commit at t=60ms)
        r1 = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={"transcript": "What is your biggest concern with online coaching?", "silent_dev": "true"},
        )
        assert r1.status_code == 200

        # Turn 2 starts IMMEDIATELY (reads pre-rubric state in Phase A, streams for 180ms while Turn 1 rubric commits!)
        r2 = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={"transcript": "We offer full mentorship at ₹25,000.", "silent_dev": "true"},
        )
        assert r2.status_code == 200

        debrief = (await client.post(f"/api/sessions/{sid}/end")).json()
        btc = debrief["behind_the_curtain"]
        # Turn 1's resolved misconception and personal_facts_disclosed MUST survive Turn 2's Phase C commit!
        assert len(btc["misconceptions_audit"]["resolved_by_you"]) >= 1
        assert "Son is in Class 12 CBSE" in btc["persona_self_memory"]["personal_facts_disclosed"]

        await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_polite_goodbye_does_not_reopen_negotiation(monkeypatch):
    await init_db()
    async def fake_stream(*args, **kwargs):
        yield "Wait, hold on. Is there any discount?", "test_provider"

    monkeypatch.setattr(llm_router, "generate_stream", fake_stream)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        product = (await client.get("/api/products")).json()[0]
        session = await client.post("/api/sessions", json={
            "product_id": product["id"], "difficulty": "medium",
            "language_style": "english", "voice_strategy": "silent_dev",
        })
        sid = session.json()["session_id"]
        res = await client.post(f"/api/sessions/{sid}/turn/stream", data={
            "transcript": "I won’t push you into something outside your budget. Goodbye.",
            "silent_dev": "true", "sync_rubric_for_test": "true",
        })
        events = _parse_sse_events(res.text)
        done = next(d for name, d in events if name == "done")
        spoken = " ".join(d["text"] for name, d in events if name == "audio_chunk")
        assert done["call_ended"] and done["outcome"] == "disqualified_cleanly"
        assert spoken == done["customer_turn"]["transcript"] and "discount" not in spoken
        assert spoken == "".join(d["delta"] for name, d in events if name == "text_delta")
