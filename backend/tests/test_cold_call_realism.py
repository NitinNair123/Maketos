"""Tests for cold-call realism across world generation, greetings, disclosure barrier, and sessions API."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import init_db
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import _COLD_CALL_DAILY_CONTEXTS, generate_customer_world_state
from app.engines.languages import LANGUAGE_KEYS, get_opening_greeting
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.main import app
from tests.auth_helpers import login_as_admin


def _build_state(call_type: str = "cold_call", archetype_override: str = "quality_skeptic", seed: int = 42):
    return generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        difficulty="medium",
        language_style="hinglish",
        archetype_override=archetype_override,
        voice_strategy_override="silent_dev",
        seed=seed,
        call_type=call_type,  # type: ignore[arg-type]
    )


def test_cold_call_world_state_unsolicited_and_guarded():
    warm = _build_state(call_type="warm_inbound", archetype_override="quality_skeptic", seed=42)
    cold = _build_state(call_type="cold_call", archetype_override="quality_skeptic", seed=42)

    assert warm.psych.call_type == "warm_inbound"
    assert FLAGSHIP_JEE_PLAYBOOK["name"] in warm.identity.known_requirement

    assert cold.psych.call_type == "cold_call"
    assert cold.identity.lead_source == "Cold outbound call (unsolicited)"
    assert "unsolicited cold call" in cold.identity.known_requirement.lower()
    assert FLAGSHIP_JEE_PLAYBOOK["name"] not in cold.identity.known_requirement
    assert FLAGSHIP_JEE_PLAYBOOK["name"] not in cold.identity.background_summary
    assert cold.self_memory.daily_context in _COLD_CALL_DAILY_CONTEXTS
    assert cold.psych.trust_score == max(20, warm.psych.trust_score - 10)
    assert cold.psych.patience_score == max(45, warm.psych.patience_score - 10)


@pytest.mark.parametrize("lang", LANGUAGE_KEYS)
def test_cold_call_opening_greetings_all_12_languages(lang: str):
    product_name = FLAGSHIP_JEE_PLAYBOOK["name"]
    male_greeting = get_opening_greeting(lang, "Rajesh", "male", call_type="cold_call")
    female_greeting = get_opening_greeting(lang, "Priya", "female", call_type="cold_call")

    assert male_greeting.strip()
    assert female_greeting.strip()
    assert product_name.lower() not in male_greeting.lower()
    assert product_name.lower() not in female_greeting.lower()
    # Unknown-number pickup should be brief and not self-identify as having enquired
    assert len(male_greeting.split()) <= 10
    assert len(female_greeting.split()) <= 10

    # Backwards compatibility for warm_inbound
    warm_male = get_opening_greeting(lang, "Rajesh", "male")
    assert "Rajesh" in warm_male


def test_cold_call_specific_greetings():
    assert get_opening_greeting("hinglish", "Rajesh", "male", call_type="cold_call") == "Hello? Haan, kaun bol raha hai?"
    assert get_opening_greeting("hinglish", "Priya", "female", call_type="cold_call") == "Hello... ji, kahan se bol rahe hain?"
    assert get_opening_greeting("english", "Rajesh", "male", call_type="cold_call") == "Hello? Who's this?"


def test_cold_call_disclosure_barrier_opening_rule():
    product_name = FLAGSHIP_JEE_PLAYBOOK["name"]
    cold = _build_state(call_type="cold_call", archetype_override="quality_skeptic", seed=7)
    cold.psych.conviction_flags.trainee_turns_completed = 0

    compiled_t0 = compile_disclosure_policy(cold)
    assert "None — unsolicited cold call from an unknown number" in compiled_t0.persona_summary
    assert product_name not in compiled_t0.persona_summary
    assert "UNSOLICITED COLD CALL:" in compiled_t0.communication_rules
    assert "NEVER say their product name before they do" in compiled_t0.communication_rules

    cold.psych.conviction_flags.trainee_turns_completed = 2
    compiled_t2 = compile_disclosure_policy(cold)
    assert "UNSOLICITED COLD CALL:" not in compiled_t2.communication_rules

    warm = _build_state(call_type="warm_inbound", archetype_override="quality_skeptic", seed=7)
    warm.psych.conviction_flags.trainee_turns_completed = 0
    compiled_warm = compile_disclosure_policy(warm)
    assert "UNSOLICITED COLD CALL:" not in compiled_warm.communication_rules


@pytest.mark.asyncio
async def test_api_sessions_cold_call_lifecycle():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        prods = (await client.get("/api/products")).json()
        assert len(prods) >= 1
        prod = prods[0]

        start_resp = await client.post(
            "/api/sessions",
            json={
                "product_id": prod["id"],
                "difficulty": "medium",
                "language_style": "hinglish",
                "call_type": "cold_call",
                "lead_info_level": "detailed",
                "voice_strategy": "silent_dev",
                "archetype_override": "quality_skeptic",
            },
        )
        assert start_resp.status_code == 200
        data = start_resp.json()
        sid = data["session_id"]

        assert data["call_type"] == "cold_call"
        assert data["lead_card"]["lead_source"] == "Cold outbound call (unsolicited)"
        assert prod["name"] not in data["opening_turn"]["transcript"]
        assert "true_budget" not in str(data)

        get_resp = await client.get(f"/api/sessions/{sid}")
        assert get_resp.status_code == 200
        state_data = get_resp.json()
        assert state_data["call_type"] == "cold_call"
        assert state_data["lead_card"]["lead_source"] == "Cold outbound call (unsolicited)"

        turn_resp = await client.post(
            f"/api/sessions/{sid}/turn",
            data={
                "transcript": "Hi, I know I caught you out of the blue — do you have 30 seconds?",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert turn_resp.status_code == 200
        assert turn_resp.json()["customer_turn"]["transcript"].strip()
