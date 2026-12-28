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
