"""Zero-credit tests for Milestone 1-3 upgrades: LLMRouter, RAG citations, Multi-Playbooks, Methodology Scorecard, Telemetry & Confidentiality."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth import compute_user_sarvam_credits
from app.config import settings
from app.database import AsyncSessionLocal, Base, init_db
from app.engines.coaching_engine import generate_coaching_debrief
from app.engines.generator_engine import ARCHETYPES, generate_customer_world_state
from app.engines.llm_client import LLMRouter, llm_router
from app.engines.playbooks import BUILTIN_PLAYBOOKS, FLAGSHIP_JEE_PLAYBOOK, FLOWSYNC_CRM_PLAYBOOK, SHIELDPAY_POS_PLAYBOOK
from app.engines.rag_engine import _extract_metrics, chunk_document_text, verify_vocal_claim_against_docs
from app.engines.rubric_scorer import apply_bounded_rubric_update
from app.engines.skill_progression import build_followup_artifacts, build_methodology_scorecard
from app.main import app
from app.models.entities import CoachingDebrief, CreditUsageLedger, Customer, Product, SessionDocument, SessionTurn, SimulationSession, User
from app.voice.base import TTSResult
import app.api.sessions as sessions_api
from app.api.products import ensure_flagship_playbook_seeded, list_products
from tests.auth_helpers import ensure_seeded_accounts, login_as_admin, login_as_limited


@pytest.fixture(autouse=True)
def _zero_credit_env(monkeypatch):
    """Ensure no test accidentally hits live Sarvam/Gemini/Groq/ElevenLabs APIs."""
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    monkeypatch.setattr(settings, "llm_primary_provider", "sarvam")
    llm_router._cooldown_until.clear()
    llm_router._consecutive_failures.clear()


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
async def test_llm_router_generate_stream_forwards_model_override(monkeypatch):
    router = LLMRouter()
    monkeypatch.setattr(settings, "sarvam_api_key", "test-sarvam-key")
    captured: dict = {}

    class _FakeStreamResp:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            yield 'data: {"choices": [{"delta": {"content": "Namaste "}}]}'
            yield 'data: {"choices": [{"delta": {"content": "ji."}}]}'
            yield "data: [DONE]"

    class _FakeClient:
        def stream(self, method, url, headers=None, json=None, timeout=None):
            captured["method"] = method
            captured["url"] = url
            captured["payload"] = json
            captured["headers"] = headers
            return _FakeStreamResp()

    with patch("app.engines.llm_client.get_shared_http_client", return_value=_FakeClient()):
        chunks = [
            item
            async for item in router.generate_stream(
                system_prompt="You are a buyer.",
                messages=[{"role": "user", "content": "Hello"}],
                model_override="glm5.3-flash",
                session_affinity="sess-stream-1",
            )
        ]

    assert chunks == [("Namaste ", "sarvam"), ("ji.", "sarvam")]
    assert captured["payload"]["model"] == "glm5.3-flash"
    assert captured["payload"]["stream"] is True
    assert captured["headers"]["x-session-affinity"] == "sess-stream-1"
    snap = router.get_telemetry_snapshot()
    assert snap["sarvam_token_factory_calls"] == 1


@pytest.mark.asyncio
async def test_call_sarvam_json_mode_think_strip_prose_extract_and_400_fallback(monkeypatch):
    router = LLMRouter()
    monkeypatch.setattr(settings, "sarvam_api_key", "test-sarvam-key")

    # 1. <think>...</think> + prose + fenced JSON extraction
    raw_content = (
        "<think>Evaluating salesperson discovery turn carefully...</think>\n"
        "Here is your structured evaluation:\n"
        "```json\n"
        '{"tags": ["asked_relevant_discovery_question"], "approval_satisfied": false}\n'
        "```\n"
        "Hope this helps."
    )
    ok_resp = httpx.Response(
        200,
        request=httpx.Request("POST", "https://api.sarvam.ai/v2/chat/completions"),
        json={"choices": [{"message": {"content": raw_content}, "finish_reason": "stop"}]},
    )

    # 2. HTTP 400 when response_format is sent -> graceful retry without response_format
    seen_payloads: list[dict] = []
    bad_400 = httpx.Response(
        400,
        request=httpx.Request("POST", "https://api.sarvam.ai/v2/chat/completions"),
        json={"error": "response_format unsupported"},
    )
    retry_ok = httpx.Response(
        200,
        request=httpx.Request("POST", "https://api.sarvam.ai/v2/chat/completions"),
        json={
            "choices": [
                {
                    "message": {
                        "content": '<think>internal</think> Result: {"tags": [], "approval_satisfied": true}'
                    },
                    "finish_reason": "stop",
                }
            ]
        },
    )

    async def fake_post_extract(_url, headers=None, json=None, timeout=None):
        return ok_resp

    with patch("app.engines.llm_client.get_shared_http_client", return_value=SimpleNamespace(post=fake_post_extract)):
        text1, prov1, _ = await router.generate(
            system_prompt="Return rubric.",
            messages=[{"role": "user", "content": "What is your goal?"}],
            json_mode=True,
        )
    assert prov1 == "sarvam"
    assert json.loads(text1) == {"tags": ["asked_relevant_discovery_question"], "approval_satisfied": False}

    async def fake_post_400(_url, headers=None, json=None, timeout=None):
        seen_payloads.append(dict(json or {}))
        if len(seen_payloads) == 1:
            return bad_400
        return retry_ok

    with patch("app.engines.llm_client.get_shared_http_client", return_value=SimpleNamespace(post=fake_post_400)):
        text2, prov2, _ = await router.generate(
            system_prompt="Return rubric.",
            messages=[{"role": "user", "content": "Any update?"}],
            json_mode=True,
        )
    assert prov2 == "sarvam"
    assert len(seen_payloads) == 2
    assert seen_payloads[0].get("response_format") == {"type": "json_object"}
    assert "response_format" not in seen_payloads[1]
    assert json.loads(text2) == {"tags": [], "approval_satisfied": True}


@pytest.mark.asyncio
async def test_llm_router_two_strike_cooldown_reset_and_telemetry(monkeypatch):
    router = LLMRouter()
    monkeypatch.setattr(settings, "sarvam_api_key", "test-sarvam-key")
    monkeypatch.setattr("app.engines.llm_client.asyncio.sleep", AsyncMock())

    post_calls = 0
    mode = "fail_503"

    async def fake_post(_url, headers=None, json=None, timeout=None):
        nonlocal post_calls
        post_calls += 1
        req = httpx.Request("POST", "https://api.sarvam.ai/v2/chat/completions")
        if mode == "fail_503":
            return httpx.Response(503, request=req, text="Service Unavailable")
        return httpx.Response(
            200,
            request=req,
            json={"choices": [{"message": {"content": "Fair point, tell me more."}, "finish_reason": "stop"}]},
        )

    fake_client = SimpleNamespace(post=fake_post)
    with patch("app.engines.llm_client.get_shared_http_client", return_value=fake_client):
        # Strike 1: 503 (retried once inside _call_with_retry -> 2 HTTP posts) -> fallback, NOT yet in cooldown
        _, p1, _ = await router.generate("Buyer prompt", [{"role": "user", "content": "Hi"}])
        assert p1 == "local_rule_fallback"
        assert router._consecutive_failures["sarvam"] == 1
        assert router._in_cooldown("sarvam") is False

        # Strike 2: second 503 -> triggers 30s cooldown
        _, p2, _ = await router.generate("Buyer prompt", [{"role": "user", "content": "Hi"}])
        assert p2 == "local_rule_fallback"
        assert router._consecutive_failures["sarvam"] == 2
        assert router._in_cooldown("sarvam") is True

        # Call 3 while in cooldown: must NOT touch HTTP client
        posts_before_cooldown_call = post_calls
        _, p3, _ = await router.generate("Buyer prompt", [{"role": "user", "content": "Hi"}])
        assert p3 == "local_rule_fallback"
        assert post_calls == posts_before_cooldown_call

        # Cooldown expires & Sarvam recovers -> resets consecutive failures + increments LLM & Token Factory counters
        router._cooldown_until["sarvam"] = 0.0
        mode = "ok"
        txt_llm, p_llm, _ = await router.generate("Buyer prompt", [{"role": "user", "content": "Hi"}])
        assert p_llm == "sarvam"
        assert "Fair point" in txt_llm
        assert router._consecutive_failures["sarvam"] == 0

        _, p_tf, _ = await router.generate(
            "Debrief prompt",
            [{"role": "user", "content": "Summarize"}],
            model_override=settings.sarvam_token_factory_model,
        )
        assert p_tf == "sarvam"

    assert router.get_telemetry_snapshot() == {
        "sarvam_llm_calls": 1,
        "sarvam_token_factory_calls": 1,
        "fallback_calls": 3,
    }


def test_rag_engine_hinglish_word_numbers_sla_and_structured_citations():
    metrics = _extract_metrics(
        "Annual plan is fifteen thousand or 25k or pachchees hazaar or 1.2 lakh with 99.9% uptime SLA, "
        "12 months validity, and 2 hours response."
    )
    assert {"15000", "25000", "120000"}.issubset(metrics["rupee_amount"])
    assert "99.9" in metrics["percent"]
    assert "12" in metrics["duration_months"]
    assert "2" in metrics["response_hours"]

    doc_text = (
        "FlowSync Ops SLA: Annual plan is ₹25,000 for 12 months. "
        "Guaranteed 99.9% uptime SLA with 2 hours priority India support response."
    )
    chunks = [
        {"filename": "flowsync_sla.pdf", "chunk_idx": ch["idx"], "text": ch["text"]}
        for ch in chunk_document_text(doc_text)
    ]

    confirmed = verify_vocal_claim_against_docs(
        "Our annual plan is pachchees hazaar for 12 months with 99.9% uptime and 2 hours response.",
        chunks,
    )
    assert confirmed["status"] == "confirmed"
    assert len(confirmed["citations"]) >= 3
    for cit in confirmed["citations"]:
        assert cit["kind"] == "confirmed"
        assert cit["filename"] == "flowsync_sla.pdf"
        assert isinstance(cit["chunk_idx"], int)
        assert len(cit["excerpt"]) <= 180
        assert cit["spoken_value"] == cit["doc_value"]

    mismatch = verify_vocal_claim_against_docs(
        "You get the full annual plan for fifteen thousand with 99.9% uptime.",
        chunks,
    )
    assert mismatch["status"] == "mismatch"
    rupee_cit = next(c for c in mismatch["citations"] if c["metric"] == "rupee_amount")
    assert rupee_cit["kind"] == "mismatch"
    assert rupee_cit["spoken_value"] == "15000"
    assert rupee_cit["doc_value"] == "25000"
    assert rupee_cit["filename"] == "flowsync_sla.pdf"
    assert len(rupee_cit["excerpt"]) <= 180


@pytest.mark.asyncio
async def test_multi_playbook_seeding_order_and_idempotency(tmp_path):
    await ensure_seeded_accounts()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        assert len(prods) >= len(BUILTIN_PLAYBOOKS)
        assert prods[0]["name"] == FLAGSHIP_JEE_PLAYBOOK["name"]
        assert prods[0]["is_builtin_template"] is True

        by_name = {p["name"]: p for p in prods}
        assert FLOWSYNC_CRM_PLAYBOOK["name"] in by_name
        assert by_name[FLOWSYNC_CRM_PLAYBOOK["name"]]["category"] == "B2B SaaS"
        assert by_name[FLOWSYNC_CRM_PLAYBOOK["name"]]["is_builtin_template"] is True

        assert SHIELDPAY_POS_PLAYBOOK["name"] in by_name
        assert by_name[SHIELDPAY_POS_PLAYBOOK["name"]]["category"] == "FinTech (SMB Payments)"
        assert by_name[SHIELDPAY_POS_PLAYBOOK["name"]]["is_builtin_template"] is True

    # Isolated SQLite DB for destructive missing-builtin re-seed, idempotency, and custom-same-name sort checks
    iso_db_path = tmp_path / "isolated_products.db"
    iso_engine = create_async_engine(f"sqlite+aiosqlite:///{iso_db_path}")
    iso_session_maker = async_sessionmaker(iso_engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with iso_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with iso_session_maker() as iso_db:
            iso_admin = User(
                username="iso_admin",
                email="iso_admin@local",
                display_name="Iso Admin",
                role="admin",
                access_tier="full",
                is_active=True,
            )
            iso_db.add(iso_admin)
            await iso_db.commit()

            await ensure_flagship_playbook_seeded(iso_db)
            await ensure_flagship_playbook_seeded(iso_db)  # idempotent double call
            builtin_count = int(
                (await iso_db.execute(select(func.count(Product.id)).where(Product.is_builtin_template.is_(True)))).scalar_one()
            )
            assert builtin_count == len(BUILTIN_PLAYBOOKS)

            # Remove one non-flagship built-in and add a custom product sharing the flagship name
            await iso_db.execute(delete(Product).where(Product.name == SHIELDPAY_POS_PLAYBOOK["name"]))
            iso_db.add(
                Product(
                    owner_user_id=iso_admin.id,
                    name=FLAGSHIP_JEE_PLAYBOOK["name"],
                    category="Custom Duplicate",
                    selling_price=19000.0,
                    currency="INR",
                    short_description="Custom product sharing flagship name",
                    target_buyer_summary="Test buyer",
                    verified_facts_json={},
                    inferred_assumptions_json={},
                    is_builtin_template=False,
                )
            )
            await iso_db.commit()

            reseeded = await list_products(current_user=iso_admin, db=iso_db)
            assert len(reseeded) == len(BUILTIN_PLAYBOOKS) + 1
            assert reseeded[0]["name"] == FLAGSHIP_JEE_PLAYBOOK["name"]
            assert reseeded[0]["is_builtin_template"] is True
            assert [p["is_builtin_template"] for p in reseeded] == [True, True, True, False]
            assert [p["name"] for p in reseeded[:3]] == [pb["name"] for pb in BUILTIN_PLAYBOOKS]
            assert reseeded[3]["category"] == "Custom Duplicate"
            assert sum(1 for p in reseeded if p["name"] == SHIELDPAY_POS_PLAYBOOK["name"]) == 1
    finally:
        await iso_engine.dispose()


@pytest.mark.asyncio
async def test_compute_user_sarvam_credits_doc_ai_pages():
    await init_db()
    async with AsyncSessionLocal() as db:
        u = User(
            username=None,
            email=None,
            display_name="DocAI Credit Test",
            role="limited",
            access_tier="limited",
        )
        db.add(u)
        await db.flush()
        db.add(
            CreditUsageLedger(
                user_id=u.id,
                provider="sarvam",
                unit_type="doc_ai_pages",
                units_used=3,
            )
        )
        await db.commit()
        try:
            credits = await compute_user_sarvam_credits(db, u)
            assert credits == 1.5
        finally:
            await db.execute(delete(CreditUsageLedger).where(CreditUsageLedger.user_id == u.id))
            await db.delete(u)
            await db.commit()


@pytest.mark.asyncio
async def test_discovery_diminishing_returns_unit_and_session_turns():
    # Unit: prior_discovery_turns >= 3 clamps discovery-only delta to (+1, 0, 0)
    base_state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
        seed=12,
    )
    s0 = apply_bounded_rubric_update(
        base_state.model_copy(deep=True),
        observed_tags=["asked_relevant_discovery_question"],
        prior_discovery_turns=0,
    )
    assert s0.psych.trust_score - base_state.psych.trust_score == 6
    assert s0.psych.perceived_value_score - base_state.psych.perceived_value_score == 4
    assert s0.psych.patience_score - base_state.psych.patience_score == 3

    s3 = apply_bounded_rubric_update(
        base_state.model_copy(deep=True),
        observed_tags=["asked_relevant_discovery_question"],
        prior_discovery_turns=3,
    )
    assert s3.psych.trust_score - base_state.psych.trust_score == 1
    assert s3.psych.perceived_value_score == base_state.psych.perceived_value_score
    assert s3.psych.patience_score == base_state.psych.patience_score

    # If paired with another positive tag, full weights apply
    s3_combo = apply_bounded_rubric_update(
        base_state.model_copy(deep=True),
        observed_tags=["asked_relevant_discovery_question", "acknowledged_emotion_with_empathy"],
        prior_discovery_turns=3,
    )
    assert s3_combo.psych.trust_score - base_state.psych.trust_score == 12  # clamped MAX_TRUST_STEP

    # End-to-end session turns via /api/sessions/{id}/turn
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        start = await client.post(
            "/api/sessions",
            json={
                "product_id": prods[0]["id"],
                "difficulty": "medium",
                "language_style": "english",
                "voice_strategy": "silent_dev",
                "archetype_override": "quality_skeptic",
            },
        )
        sid = start.json()["session_id"]
        try:
            for q in (
                "What is your main goal right now?",
                "What is your biggest concern with current coaching?",
                "Why are you looking for a change this month?",
                "What is your timeline for starting?",
            ):
                resp = await client.post(
                    f"/api/sessions/{sid}/turn",
                    data={"transcript": q, "silent_dev": "true", "sync_rubric_for_test": "true"},
                )
                assert resp.status_code == 200

            debrief = (await client.post(f"/api/sessions/{sid}/end")).json()
            traj = debrief["behind_the_curtain"]["turn_by_turn_trajectory"]
            cust_traj = [row for row in traj if row["speaker"] == "customer"]
            # Opening + 4 turns => customer indices 0,1,2,3,4; turn 4 gained only +1 trust over turn 3
            assert cust_traj[2]["trust_score"] - cust_traj[1]["trust_score"] == 6
            assert cust_traj[3]["trust_score"] - cust_traj[2]["trust_score"] == 6
            assert cust_traj[4]["trust_score"] - cust_traj[3]["trust_score"] == 1
            assert cust_traj[4]["perceived_value_score"] == cust_traj[3]["perceived_value_score"]
        finally:
            await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_debrief_methodology_scorecard_followup_stack_rag_audit_and_legacy_compat():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        start = await client.post(
            "/api/sessions",
            json={
                "product_id": prods[0]["id"],
                "difficulty": "medium",
                "language_style": "english",
                "voice_strategy": "silent_dev",
                "archetype_override": "bargain_hunter",
            },
        )
        sid = start.json()["session_id"]
        try:
            # Pin distinctive secret numbers in DB to verify zero secret leaks in followup_artifacts
            async with AsyncSessionLocal() as db:
                sim = await db.get(SimulationSession, sid)
                cust = await db.get(Customer, sim.customer_id)
                st = cust.world_state_json
                st["price"]["hard_budget_cap"] = 27432.0
                st["truth"]["true_budget"] = 27432.0
                st["price"]["initial_reservation_price"] = 23678.0
                st["price"]["current_reservation_price"] = 23678.0
                st["truth"]["true_competitor_price"] = 4819.0
                cust.world_state_json = st
                await db.commit()

            up = await client.post(
                f"/api/sessions/{sid}/documents",
                files={"file": ("jee_brochure.txt", b"RankBoost Live annual fee is Rs 25,000 with 14-day full refund.", "text/plain")},
            )
            assert up.status_code == 200

            t1 = await client.post(
                f"/api/sessions/{sid}/turn",
                data={
                    "transcript": "What problem are you facing? We offer 14-day refund at Rs 25,000.",
                    "silent_dev": "true",
                    "sync_rubric_for_test": "true",
                },
            )
            assert t1.status_code == 200
            assert t1.json()["doc_verification_status"] == "confirmed"
            assert t1.json()["doc_verification_detail"]["citations"][0]["filename"] == "jee_brochure.txt"

            t2 = await client.post(
                f"/api/sessions/{sid}/turn",
                data={
                    "transcript": "I can offer you the full batch for Rs 15,000 today.",
                    "silent_dev": "true",
                    "sync_rubric_for_test": "true",
                },
            )
            assert t2.status_code == 200
            assert t2.json()["doc_verification_status"] == "mismatch"

            before = (await client.get("/api/rewards")).json()
            report = (await client.post(f"/api/sessions/{sid}/end")).json()
            scorecard = report["methodology_scorecard"]
            receipt = report["reward"]
            assert receipt["breakdown"]["performance"] == scorecard["overall_score"]
            assert (await client.post(f"/api/sessions/{sid}/end")).json()["reward"] == receipt
            assert (await client.get(f"/api/sessions/{sid}/debrief")).json()["reward"] == receipt
            after = (await client.get("/api/rewards")).json()
            assert after["calls"] == before["calls"] + 1
            assert after["balance"] == before["balance"] + receipt["points"]
            assert 0 <= scorecard["overall_score"] <= 100
            assert scorecard["grade"] in {"S", "A", "B", "C", "D"}
            assert len(scorecard["stages"]) == 6
            assert {s["key"] for s in scorecard["stages"]} == {
                "discovery_spin",
                "value_anchoring",
                "objection_resolution",
                "authority_meddic",
                "margin_batna",
                "ethical_closing",
            }

            followup = report["followup_artifacts"]
            assert followup["recommended_drill"]["skill_key"]
            assert len(followup["whatsapp_recap"]) <= 480
            assert followup["email_subject"]
            leaked_blob = (followup["whatsapp_recap"] + " " + followup["email_body"]).replace(",", "")
            for secret in ("27432", "23678", "4819"):
                assert secret not in leaked_blob

            stack = report["sarvam_stack_used"]
            assert len(stack) == 11
            assert {item["key"] for item in stack} == {
                "llm",
                "token_factory",
                "prism",
                "stt",
                "tts",
                "translate",
                "doc_ai",
                "dictate",
                "voice_agents",
                "content_studio",
                "cowork",
            }

            rag_audit = report["behind_the_curtain"]["rag_audit"]
            assert rag_audit["documents_shared"] == 1
            assert rag_audit["confirmed_claims"] >= 1
            assert rag_audit["mismatched_claims"] >= 1
            assert len(rag_audit["events"]) >= 2

            # Legacy debrief compatibility: old CoachingDebrief row without new keys loads cleanly
            async with AsyncSessionLocal() as db:
                row = (await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == sid))).scalar_one()
                legacy = {
                    "outcome": report["outcome"],
                    "coaching_flags": report["coaching_flags"],
                    "what_went_well": report["what_went_well"],
                    "mistakes_and_missed_opportunities": report["mistakes_and_missed_opportunities"],
                    "what_to_say_instead": report["what_to_say_instead"],
                    "earned_achievements": report["earned_achievements"],
                    "behind_the_curtain": {
                        k: v for k, v in report["behind_the_curtain"].items() if k != "rag_audit"
                    },
                }
                row.report_json = legacy
                await db.commit()

            legacy_resp = await client.get(f"/api/sessions/{sid}/debrief")
            assert legacy_resp.status_code == 200
            legacy_data = legacy_resp.json()
            assert "methodology_scorecard" not in legacy_data
            assert "rag_audit" not in legacy_data["behind_the_curtain"]

            debrief_tsx = (
                Path(__file__).resolve().parents[2] / "frontend" / "src" / "app" / "debrief" / "[sessionId]" / "page.tsx"
            ).read_text(encoding="utf-8")
            assert "report.methodology_scorecard &&" in debrief_tsx
            assert "report.followup_artifacts &&" in debrief_tsx
            assert "report.sarvam_stack_used &&" in debrief_tsx
            assert "btc.rag_audit &&" in debrief_tsx
        finally:
            await client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_session_turn_metadata_prism_visibility_and_system_status_scoping():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as admin_client:
        admin_user = await login_as_admin(admin_client)
        prods = (await admin_client.get("/api/products")).json()
        start = await admin_client.post(
            "/api/sessions",
            json={
                "product_id": prods[0]["id"],
                "difficulty": "medium",
                "language_style": "english",
                "voice_strategy": "silent_dev",
            },
        )
        sid = start.json()["session_id"]
        extra_ledger_ids: list[str] = []
        try:
            t1 = await admin_client.post(
                f"/api/sessions/{sid}/turn",
                data={
                    "transcript": "What is your goal? Also I can offer ₹22,000.",
                    "silent_dev": "true",
                    "sync_rubric_for_test": "true",
                },
            )
            assert t1.status_code == 200

            # Seed _turn_prism & _turn_rag on trainee turn to verify active vs completed visibility
            async with AsyncSessionLocal() as db:
                trainee_turn = (
                    await db.execute(
                        select(SessionTurn).where(SessionTurn.session_id == sid, SessionTurn.speaker == "trainee")
                    )
                ).scalar_one()
                trainee_turn.state_snapshot_json = {
                    **(trainee_turn.state_snapshot_json or {}),
                    "_turn_prism": {"provider": "sarvam_prism", "scores": {"asked_relevant_discovery_question": 0.91}},
                    "_turn_rag": {"status": "confirmed", "summary": "rupee amount=22000", "citations": []},
                }
                await db.commit()

            active_detail = (await admin_client.get(f"/api/sessions/{sid}")).json()
            active_trainee = [t for t in active_detail["turns"] if t["speaker"] == "trainee"][0]
            assert active_trainee["detected_price_offer"] == 22000.0
            assert isinstance(active_trainee["rubric_tags"], list)
            assert active_trainee["doc_verification_status"] == "confirmed"
            assert active_trainee["doc_verification_detail"]["summary"] == "rupee amount=22000"
            assert "prism_scores" not in active_trainee

            await admin_client.post(f"/api/sessions/{sid}/end")
            done_detail = (await admin_client.get(f"/api/sessions/{sid}")).json()
            done_trainee = [t for t in done_detail["turns"] if t["speaker"] == "trainee"][0]
            assert done_trainee["prism_scores"] == {"asked_relevant_discovery_question": 0.91}

            # Verify /api/system/status archetypes + scoped sarvam_telemetry (limited vs admin)
            async with AsyncClient(transport=transport, base_url="http://test") as lim_client:
                lim_user = await login_as_limited(lim_client)
                async with AsyncSessionLocal() as db:
                    r_admin = CreditUsageLedger(
                        user_id=admin_user["id"],
                        provider="sarvam_prism",
                        unit_type="rubric_turns",
                        units_used=7,
                    )
                    r_lim = CreditUsageLedger(
                        user_id=lim_user["id"],
                        provider="sarvam_prism",
                        unit_type="rubric_turns",
                        units_used=2,
                    )
                    db.add_all([r_admin, r_lim])
                    await db.commit()
                    extra_ledger_ids.extend([r_admin.id, r_lim.id])

                lim_status = (await lim_client.get("/api/system/status")).json()
                admin_status = (await admin_client.get("/api/system/status")).json()

                assert len(admin_status["archetypes"]) == len(ARCHETYPES) == 10
                assert lim_status["sarvam_telemetry"]["prism_calls"] == 2
                assert admin_status["sarvam_telemetry"]["prism_calls"] >= 9
                for key in (
                    "llm_calls",
                    "token_factory_calls",
                    "prism_calls",
                    "stt_requests",
                    "tts_requests",
                    "translate_requests",
                    "doc_ai_pages",
                ):
                    assert key in admin_status["sarvam_telemetry"]
        finally:
            if extra_ledger_ids:
                async with AsyncSessionLocal() as db:
                    await db.execute(delete(CreditUsageLedger).where(CreditUsageLedger.id.in_(extra_ledger_ids)))
                    await db.commit()
            await admin_client.delete(f"/api/sessions/{sid}")


@pytest.mark.asyncio
async def test_streaming_sse_batches_tts_credits_without_per_chunk_db_writes(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-sarvam-key")

    async def fake_stream(system_prompt, messages, max_tokens=180, temperature=0.65, model_override=None, **_kw):
        yield "First chunk has six clear words. ", "sarvam"
        yield "Second chunk also has six clear words.", "sarvam"

    async def fake_sarvam_synth(text, voice_id, language_code, emotion, **_kw):
        return TTSResult(
            audio_base64="ZmFrZQ==",
            mime_type="audio/wav",
            provider="sarvam",
            voice_id=voice_id,
            characters_billed=len(text),
            latency_ms=4,
            use_browser_speech_fallback=False,
        )

    synth_calls: list[dict] = []
    real_synth = sessions_api.synthesize_pinned_customer_voice

    async def spy_synth(*args, **kwargs):
        synth_calls.append(dict(kwargs))
        return await real_synth(*args, **kwargs)

    session_local_opens = 0
    real_session_local = sessions_api.AsyncSessionLocal

    def spy_session_local(*args, **kwargs):
        nonlocal session_local_opens
        session_local_opens += 1
        return real_session_local(*args, **kwargs)

    async def fake_generate(system_prompt, messages, json_mode=False, max_tokens=240, temperature=0.65, **_kw):
        return llm_router._offline_fallback(system_prompt, messages, json_mode), "local_rule_fallback", 1

    monkeypatch.setattr(llm_router, "generate_stream", fake_stream)
    monkeypatch.setattr(llm_router, "generate", fake_generate)
    monkeypatch.setattr("app.engines.conversation_engine.evaluate_turn_with_prism", AsyncMock(return_value=None))
    monkeypatch.setattr("app.voice.router.sarvam_provider.synthesize", fake_sarvam_synth)
    monkeypatch.setattr(sessions_api, "synthesize_pinned_customer_voice", spy_synth)
    monkeypatch.setattr(sessions_api, "AsyncSessionLocal", spy_session_local)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        start = await client.post(
            "/api/sessions",
            json={
                "product_id": prods[0]["id"],
                "difficulty": "medium",
                "language_style": "english",
                "voice_strategy": "sarvam",
            },
        )
        sid = start.json()["session_id"]
        try:
            synth_calls.clear()
            session_local_opens = 0
            resp = await client.post(
                f"/api/sessions/{sid}/turn/stream",
                data={
                    "transcript": "How does your refund policy protect us?",
                    "silent_dev": "false",
                    "tts_mode": "fast",
                    "sync_rubric_for_test": "true",
                },
            )
            assert resp.status_code == 200
            events = _parse_sse_events(resp.text)
            audio_events = [p for ev, p in events if ev == "audio_chunk"]
            assert len(audio_events) == 2

            # Multiple chunks synthesized, ALL with db=None, skip_credit_log=True, and incrementing precomputed offsets
            assert len(synth_calls) == 2
            assert all(c["db"] is None for c in synth_calls)
            assert all(c["skip_credit_log"] is True for c in synth_calls)
            assert synth_calls[1]["precomputed_provider_chars"] > synth_calls[0]["precomputed_provider_chars"]
            # Only 1 AsyncSessionLocal() write transaction (Phase C), NEVER per-chunk writes
            assert session_local_opens == 1

            async with AsyncSessionLocal() as db:
                tts_rows = (
                    await db.execute(
                        select(CreditUsageLedger).where(
                            CreditUsageLedger.session_id == sid,
                            CreditUsageLedger.provider == "sarvam",
                            CreditUsageLedger.unit_type == "characters",
                        )
                    )
                ).scalars().all()
                # Turn stream emits ONE batched characters ledger entry (opening turn had 1 + stream turn had 1)
                expected_turn_chars = sum(len(e["text"]) for e in audio_events)
                assert any(r.units_used == expected_turn_chars for r in tts_rows)
                assert sum(1 for r in tts_rows if r.units_used == expected_turn_chars) == 1
        finally:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(CreditUsageLedger).where(CreditUsageLedger.session_id == sid))
                await db.commit()
            await client.delete(f"/api/sessions/{sid}")


def test_confidentiality_no_private_beta_tts_or_preview_urls_in_tracked_files():
    repo_root = Path(__file__).resolve().parents[2]
    tracked = subprocess.check_output(["git", "ls-files"], cwd=repo_root, text=True).splitlines()
    forbidden_patterns = (
        "preview" + ".sarvam",
        "beta" + ".sarvam",
        "sarvam.ai" + "/docs",
    )
    leaks: list[str] = []
    for rel in tracked:
        fpath = repo_root / rel
        if not fpath.is_file():
            continue
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore").lower()
        except Exception:
            continue
        for pat in forbidden_patterns:
            if pat in content:
                leaks.append(f"{rel}: {pat}")
    assert leaks == [], f"Confidentiality leaks found: {leaks}"
