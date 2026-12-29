import base64
import io
import wave

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.auth import get_current_user
from app.database import Base, get_db
from app.engines.delivery import DeliverySample, review_delivery, validated_sample
from app.engines.conversation_engine import prepare_fast_speaking_turn
from app.engines.languages import LANGUAGE_KEYS, pickup
from app.main import app
from app.models.entities import User
from tests.test_cold_call_realism import _build_state


@pytest.mark.parametrize("language", LANGUAGE_KEYS)
def test_warm_enquiry_and_cold_context(language):
    for kind in ("warm_inbound", "cold_call"):
        state = _build_state(call_type=kind)
        state.psych.language_style = language
        opening = pickup(state.psych, "Anu", "female")
        assert ("Anu" in opening) == (kind == "warm_inbound")
        _, _, prompt, _ = prepare_fast_speaking_turn(state, [{"role": "assistant", "content": opening}], "Hello")
        assert ("WARM INBOUND:" in prompt) == (kind == "warm_inbound")
        assert ("COLD OUTBOUND:" in prompt) == (kind == "cold_call")


def test_cold_pickup_withholds_budget_and_competitor_prices():
    from app.engines.disclosure_barrier import compile_disclosure_policy

    state = _build_state(call_type="cold_call")
    state.price.budget_disclosure_style = "open"
    cold = compile_disclosure_policy(state)
    assert "Do NOT reveal" in cold.budget_instruction
    assert "₹" not in cold.budget_instruction + cold.competitor_claim_instruction + cold.persona_summary
    state.psych.call_type = "warm_inbound"
    assert "₹" in compile_disclosure_policy(state).budget_instruction


def test_four_minute_voice_upload_limit():
    from app.security import RequestBodySizeLimitMiddleware as Limits
    def encode(seconds):
        with io.BytesIO() as f:
            with wave.open(f, "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(bytes([0, 5]) * (16000 * seconds))
            return base64.b64encode(f.getvalue()).decode()
    sample = DeliverySample(consent=True, wav=encode(240))
    assert validated_sample(sample.wav)[1] == 240
    assert len(sample.model_dump_json()) < Limits._max_bytes_for_path("/api/sessions/example/end")
    assert Limits._max_bytes_for_path("/api/team") == Limits.DEFAULT_MAX_BYTES
    with pytest.raises(ValueError):
        validated_sample(encode(241))


@pytest.mark.asyncio
async def test_delivery_no_audio_or_no_consent():
    with io.BytesIO() as f:
        with wave.open(f, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(bytes(80000))
        silence = base64.b64encode(f.getvalue()).decode()
    for audio in (silence, "bad file"):
        assert (await review_delivery(DeliverySample(wav=audio, consent=True))) == {"status": "insufficient"}
    assert await review_delivery(DeliverySample(wav="test")) == {"status": "no_sample"}


@pytest.mark.asyncio
async def test_assigned_coach_only_and_revocation():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        admin = User(role="admin", access_tier="full")
        coach, trainee, other = User(), User(), User()
        db.add_all([admin, coach, trainee, other])
        await db.commit()
        actor = admin
        app.dependency_overrides[get_current_user] = lambda: actor
        app.dependency_overrides[get_db] = lambda: db
        url = "/api/team/assignments/" + trainee.id
        progress = "/api/team/progress/" + trainee.id
        suggest = "/api/team/suggest/" + trainee.id
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                assert (await c.put(url, json={"coach_id":trainee.id})).status_code == 400
                assert (await c.put(url, json={"coach_id":coach.id})).status_code == 200
                actor = other
                assert (await c.get(progress)).status_code == 404
                assert (await c.post(suggest, json={"message":"x"})).status_code == 404
                assert (await c.put(url,json={"coach_id":other.id})).status_code == 403
                actor = coach
                assert (await c.get(progress)).json()["calls"] == []
                assert (await c.post(suggest,json={"message":"Pause after the question."})).status_code == 200
                actor = trainee
                note = (await c.get("/api/team")).json()["notes"][0]
                ack = "/api/team/acknowledge/" + note["id"]
                assert (await c.post(ack)).status_code == 200
                actor = coach
                assert (await c.post(ack)).status_code == 404
                assert (await c.get(progress)).json()["notes"][0]["acknowledged"]
                actor = admin
                assert (await c.put(url,json={"coach_id":None})).status_code == 200
                actor = coach
                assert (await c.get(progress)).status_code == 404
        finally:
            app.dependency_overrides.pop(get_current_user)
            app.dependency_overrides.pop(get_db)
    await engine.dispose()

@pytest.mark.asyncio
async def test_supervisor_roster_kpis_drills_and_note_delete():
    from app.models.entities import CoachingDebrief, Customer, Product, SimulationSession

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        admin = User(role="admin", access_tier="full", display_name="Admin")
        coach = User(display_name="Lead Coach", username="lead")
        other = User(display_name="Other Coach", username="other")
        trainee = User(
            display_name="Riya",
            username="riya",
            skill_profile_json={"rewards_v1": {"earned": 280, "balance": 120, "calls": 4, "owned": ["ocean"], "active": "ocean", "wins": {"ocean": 1}}},
        )
        prod = Product(name="RankBoost", selling_price=25000, short_description="x", target_buyer_summary="y")
        db.add_all([admin, coach, other, trainee, prod])
        await db.commit()
        cust = Customer(
            user_id=trainee.id,
            product_id=prod.id,
            full_name="Suresh",
            difficulty="hard",
            pinned_voice_provider="sarvam",
            pinned_voice_id="v1",
            world_state_json={"psych": {"call_type": "cold_call", "language_mode": "hinglish"}},
        )
        db.add(cust)
        await db.commit()
        sess = SimulationSession(
            user_id=trainee.id,
            product_id=prod.id,
            customer_id=cust.id,
            prompt_version="v2.4.1",
            status="completed",
            final_outcome="purchased",
            channel_type="voice",
            is_practice_branch=False,
        )
        db.add(sess)
        await db.commit()
        deb = CoachingDebrief(
            session_id=sess.id,
            report_json={
                "combined_score": 82,
                "coaching_flags": ["monologue_detected", "premature_discount"],
                "methodology_scorecard": {
                    "overall_score": 84,
                    "stages": [
                        {"label": "Discovery", "score": 60},
                        {"label": "Value", "score": 88},
                    ],
                },
                "delivery": {"confidence": 78, "modulation": 72},
                "transcript_secret": "SHOULD_NEVER_LEAK",
            },
        )
        db.add(deb)
        await db.commit()

        actor = admin
        app.dependency_overrides[get_current_user] = lambda: actor
        app.dependency_overrides[get_db] = lambda: db
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                assert (await c.put(f"/api/team/assignments/{trainee.id}", json={"coach_id": coach.id})).status_code == 200

                # Coach overview includes rich roster summary with gaming level & weakest skill.
                actor = coach
                ov = (await c.get("/api/team")).json()
                assert len(ov["roster_summary"]) == 1
                row = ov["roster_summary"][0]
                assert row["avg_method"] == 84.0
                assert row["close_rate_pct"] == 100.0
                assert row["level"] == 2
                assert row["weakest_skill"] == {"name": "Discovery", "score": 60}

                # Coach progress includes KPIs, recurring flags, rewards & NO transcript leak.
                prog = (await c.get(f"/api/team/progress/{trainee.id}")).json()
                assert prog["kpis"]["total_calls"] == 1
                assert prog["kpis"]["avg_confidence"] == 78.0
                assert prog["recurring_flags"][0]["flag"] == "monologue_detected"
                assert prog["calls"][0]["language"] == "hinglish"
                assert prog["calls"][0]["difficulty"] == "hard"
                assert "SHOULD_NEVER_LEAK" not in str(prog)

                # Assign drill & verify rewards_v1 is preserved.
                d_res = await c.put(
                    f"/api/team/drill/{trainee.id}",
                    json={"drill": {"skill": "Discovery", "call_type": "cold_call", "difficulty": "hard", "target_score": 75, "note": "Ask 2 open questions"}},
                )
                assert d_res.status_code == 200
                assert d_res.json()["assigned_drill"]["skill"] == "Discovery"
                assert d_res.json()["assigned_drill"]["completed"] is False

                # Other coach cannot set drill.
                actor = other
                assert (await c.put(f"/api/team/drill/{trainee.id}", json={"drill": None})).status_code == 404

                # Trainee completes drill while preserving rewards_v1.
                actor = trainee
                t_ov = (await c.get("/api/team")).json()
                assert t_ov["assigned_drill"]["skill"] == "Discovery"
                comp = await c.post("/api/team/drill/complete")
                assert comp.status_code == 200
                assert comp.json()["assigned_drill"]["completed"] is True
                await db.refresh(trainee)
                assert trainee.skill_profile_json["rewards_v1"]["earned"] == 280

                # Coach sends note, other coach cannot delete, authoring coach can delete.
                actor = coach
                assert (await c.post(f"/api/team/suggest/{trainee.id}", json={"message": "Try silence after asking."})).status_code == 200
                nid = (await c.get(f"/api/team/progress/{trainee.id}")).json()["notes"][0]["id"]
                actor = other
                assert (await c.delete(f"/api/team/notes/{nid}")).status_code == 404
                actor = coach
                assert (await c.delete(f"/api/team/notes/{nid}")).status_code == 200
                assert (await c.get(f"/api/team/progress/{trainee.id}")).json()["notes"] == []
        finally:
            app.dependency_overrides.pop(get_current_user)
            app.dependency_overrides.pop(get_db)
    await engine.dispose()
