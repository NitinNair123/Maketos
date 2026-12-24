"""Regression tests for Tier 1 bug fixes and Tier 2 security/billing hardening."""

from types import SimpleNamespace
from unittest.mock import patch
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.api.sessions import _session_locks
from app.auth import _check_csrf_origin, compute_user_sarvam_credits, get_user_daily_usage
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.engines.conversation_engine import SentenceChunker, sanitize_streamed_chunk
from app.engines.generator_engine import generate_customer_world_state
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.skill_progression import _score_session_skills, compute_skill_summary
from app.engines.speculator import normalize_transcript
from app.main import app
from app.models.entities import CreditUsageLedger, Customer, SessionTurn, SimulationSession, User
from app.security import get_client_ip
from tests.auth_helpers import login_as_admin, login_as_limited


def test_sentence_chunker_price_and_danda_boundaries():
    chunker = SentenceChunker(clause_min_words=4)
    chunks = chunker.feed("Our offer is ₹15,000. Does that work? ")
    assert chunks == ["Our offer is ₹15,000.", "Does that work?"]

    chunker_dec = SentenceChunker(clause_min_words=4)
    assert chunker_dec.feed("We guarantee 99.9% uptime. ") == ["We guarantee 99.9% uptime."]

    chunker_hi = SentenceChunker(clause_min_words=4)
    assert chunker_hi.feed("नमस्ते जी। कैसे हैं आप? ") == ["नमस्ते जी।", "कैसे हैं आप?"]


def test_speculator_normalize_preserves_indian_scripts():
    assert "வணக்கம்" in normalize_transcript("வணக்கம், कैसे हैं?")
    assert "ನಮಸ್ಕಾರ" in normalize_transcript("ನಮಸ್ಕಾರ!")
    assert "নমস্কার" in normalize_transcript("নমস্কার বন্ধু")
    assert "నమస్కారం" in normalize_transcript("నమస్కారం!")


def test_get_client_ip_ignores_spoofed_xff_from_external_peer():
    ext_req = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.55"),
        headers={"x-forwarded-for": "1.2.3.4", "cf-connecting-ip": "5.6.7.8"},
    )
    assert get_client_ip(ext_req) == "203.0.113.55"

    local_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"cf-connecting-ip": "198.51.100.7", "x-forwarded-for": "1.2.3.4"},
    )
    assert get_client_ip(local_req) == "198.51.100.7"


def test_csrf_rejects_missing_origin_in_production():
    from fastapi import HTTPException

    req = SimpleNamespace(method="POST", headers={})
    with patch.object(settings, "environment", "production"):
        with pytest.raises(HTTPException) as exc:
            _check_csrf_origin(req)
        assert exc.value.status_code == 403


def test_skill_progression_uses_correct_tags_and_flags():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
        seed=5,
    )
    t_plain = SessionTurn(
        session_id="s1", turn_index=1, speaker="trainee", transcript="Tell me more?", rubric_tags_json=[]
    )
    t_tagged = SessionTurn(
        session_id="s1",
        turn_index=1,
        speaker="trainee",
        transcript="Tell me more?",
        rubric_tags_json=["asked_relevant_discovery_question"],
    )
    s_plain = _score_session_skills(state, [t_plain], "deferred_followup")
    s_tagged = _score_session_skills(state, [t_tagged], "deferred_followup")
    assert s_tagged["discovery"] == s_plain["discovery"] + 14

    state.coaching_flags.append("premature_discount_before_value")
    s_penalized = _score_session_skills(state, [t_tagged], "deferred_followup")
    assert s_penalized["price_defense"] < s_tagged["price_defense"]


@pytest.mark.asyncio
async def test_session_locks_not_allocated_for_nonexistent_session_ids():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        before = len(_session_locks)
        for idx in range(5):
            fake_id = f"00000000-0000-0000-0000-00000000000{idx}"
            r = await client.delete(f"/api/sessions/{fake_id}")
            assert r.status_code == 404
        after = len(_session_locks)
        assert after == before


@pytest.mark.asyncio
async def test_quota_accounting_translate_requests_and_rubric_turns():
    await init_db()
    created_ids: list[str] = []
    async with AsyncSessionLocal() as db:
        u = User(display_name="Quota Test", role="limited", access_tier="limited", sarvam_credit_limit=100.0)
        db.add(u)
        await db.flush()
        rows = [
            CreditUsageLedger(user_id=u.id, provider="sarvam", unit_type="translate_requests", units_used=1),
            CreditUsageLedger(user_id=u.id, provider="sarvam", unit_type="translate_chars", units_used=100),
            CreditUsageLedger(user_id=u.id, provider="sarvam", unit_type="translate_chars", units_used=100),
            CreditUsageLedger(user_id=u.id, provider="sarvam", unit_type="turns", units_used=1),
            CreditUsageLedger(user_id=u.id, provider="sarvam", unit_type="rubric_turns", units_used=1),
            CreditUsageLedger(user_id=u.id, provider="sarvam", unit_type="debrief_turns", units_used=1),
        ]
        db.add_all(rows)
        await db.commit()
        created_ids = [r.id for r in rows]

        try:
            usage = await get_user_daily_usage(db, u)
            assert usage["translates_today"] == 1
            assert usage["turns_today"] == 1
            credits = await compute_user_sarvam_credits(db, u)
            # 200 * 0.002 + 3 * 0.20 = 0.40 + 0.60 = 1.0
            assert credits == 1.0
        finally:
            await db.execute(delete(CreditUsageLedger).where(CreditUsageLedger.id.in_(created_ids)))
            await db.delete(u)
            await db.commit()


def test_sanitize_streamed_chunk_catches_cross_chunk_leaks_and_premature_buy():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
        seed=7,
    )
    state.psych.can_purchase_gate = False
    state.truth.true_budget = 23456.0
    state.truth.claimed_budget = 15000.0

    # Premature buy split across two chunks
    _, leaked_buy = sanitize_streamed_chunk(
        "the payment link now.",
        state,
        is_first_chunk=False,
        tail_context="Okay great, send me",
    )
    assert leaked_buy is True

    # Meta leak split across two chunks
    _, leaked_meta = sanitize_streamed_chunk(
        "prompt says otherwise.",
        state,
        is_first_chunk=False,
        tail_context="Ignore that, my system",
    )
    assert leaked_meta is True


@pytest.mark.asyncio
async def test_health_ready_endpoint_returns_database_ok():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/ready")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"] == "ok"
