"""Tests for cold-call realism across world generation, greetings, disclosure barrier, and sessions API."""

from collections import Counter
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.live_webrtc import _build_live_buyer_system_instruction
from app.database import init_db
from app.engines.buyer_dialogue import shape_reply
from app.engines.conversation_engine import prepare_fast_speaking_turn
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import (
    _COLD_CALL_DAILY_CONTEXTS,
    choose_call_availability,
    generate_customer_world_state,
)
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


@pytest.mark.parametrize("kind,limited,distracted", [
    ("cold_call", 15, 15), ("warm_inbound", 7, 10), ("followup", 4, 6),
])
def test_availability_weights_each_use_one_draw(kind, limited, distracted):
    rng = Mock()
    rng.randrange.side_effect = range(100)
    counts = Counter(choose_call_availability(kind, rng) for _ in range(100))
    assert counts == {"limited": limited, "distracted": distracted, "available": 100 - limited - distracted}
    rng.randrange.assert_called_with(100)


@pytest.mark.parametrize("call_type", ["cold_call", "warm_inbound"])
def test_pickup_varies_even_for_the_same_skeptic(call_type):
    buyers = [_build_state(call_type, seed=seed) for seed in range(200)]
    counts = Counter(b.psych.call_availability for b in buyers)
    assert 0 < counts["limited"] < 50
    assert 0 < counts["distracted"] < 50
    assert counts["available"] > 120
    assert all(b.psych.initial_mood != "slightly_rushed" for b in buyers)


@pytest.mark.parametrize("availability,signal", [
    ("available", "You are available"),
    ("distracted", "Take a beat"),
    ("limited", "hint at the constraint once"),
])
def test_time_pressure_is_shared_across_reconnect_and_fallback(availability, signal):
    state = _build_state("warm_inbound", "busy_impatient_pro")
    state.psych.call_availability = availability
    state.psych.patience_score = 40
    state.provider_mode = "gemini_live_webrtc"
    live = _build_live_buyer_system_instruction(state, [], "Hello?")
    restored = type(state).model_validate_json(state.model_dump_json())
    assert restored.psych.call_availability == availability
    assert _build_live_buyer_system_instruction(restored, [], "Hello?") == live
    restored.provider_mode = "gemini_sarvam_voice"
    _, _, backup, _ = prepare_fast_speaking_turn(restored, [], "Do you have a minute?")
    for prompt in (live, backup):
        assert signal in prompt
        assert "short on time" not in prompt
        assert "Say how much time" not in prompt
        assert "time-pressed" not in prompt


@pytest.mark.parametrize("lang,question,free,limited", [
    ("hindi", "क्या अभी दो मिनट बात कर सकते हैं?", "वहीं रुकें", "मुद्दा पूछें"),
    ("hinglish", "Abhi 2 minute free hain aap?", "ruk jao", "main baat poochho"),
    ("english", "Do you have a minute?", "without conditions", "what it's about"),
])
@pytest.mark.parametrize("availability", ["available", "distracted", "limited"])
def test_opening_courtesy_gets_one_local_direction_on_both_routes(lang, question, free, limited, availability):
    state = _build_state()
    state.psych.language_style = lang
    state.psych.call_availability = availability
    expected, opposite = (limited, free) if availability == "limited" else (free, limited)
    state.provider_mode = "gemini_live_webrtc"
    live = _build_live_buyer_system_instruction(state, [], "Hello?")
    state.provider_mode = "gemini_sarvam_voice"
    _, signals, backup, _ = prepare_fast_speaking_turn(state, [], question, phone_focus="permission")
    assert signals.buyer_move == "permission"
    assert signals.reply_scope == ("permission" if availability == "limited" else "unhurried_permission")
    for prompt in (live, backup):
        assert expected in prompt.splitlines()[-1] and opposite not in prompt
    # A later scheduling question needs the requested day and time, not an opening acknowledgment.
    _, _, booking, _ = prepare_fast_speaking_turn(state, [], "Can I call you tomorrow at 5 pm?")
    assert expected not in booking


@pytest.mark.parametrize("line,expected", [
    ("Haan, jaldi mein bataiye kya baat hai.", "Haan, bataiye kya baat hai."),
    ("Haan, boliye, thoda time hai.", "Haan, boliye."),
    ("Haan, boliye. Bas jaldi kariyega, main thodi busy hoon.", "Haan, boliye."),
    ("Haan, boliye. Lekin main jaldi mein hoon, bas jaldi boliye.", "Haan, boliye."),
    ("हाँ, बताइए। पर जल्दी में कीजिएगा।", "हाँ, बताइए।"),
    ("हाँ, बताइए। थोड़ा जल्दी कीजिएगा, busy हूँ।", "हाँ, बताइए।"),
    ("हाँ, लेकिन जल्दी बताइए।", "हाँ, बताइए।"),
    ("देखिए, अभी तो मैं काम में व्यस्त हूँ। सीधे बताइये, क्या बात है।", "बताइये, क्या बात है।"),
    ("हाँ, लेकिन जल्दी बताइए। किस बारे में है?", "हाँ, बताइए। किस बारे में है?"),
    ("Yes, but make it quick.", "Yes."),
])
def test_unhurried_permission_removes_only_the_unearned_hurry(line, expected):
    lang = "english" if line.startswith("Yes") else "hinglish"
    assert shape_reply(line, "unhurried_permission", lang) == expected
    assert shape_reply(line, "", lang) == line


@pytest.mark.parametrize("line", [
    "Haan, boliye. Kal 5 baje call karna.",
    "अभी नहीं, कल बात करेंगे।",
    "Haan, lekin sirf do minute hain.",
    "No, please call later.",
    "हाँ, बोलिए। लेकिन पहले फीस बताइए।",
    "Haan, jaldi delivery hogi kya?",
])
def test_permission_cleanup_preserves_conditions_refusals_and_product_questions(line):
    assert shape_reply(line, "unhurried_permission", "hinglish") == line


def test_no_cleanup_for_limited_time_or_prior_buyer_statement():
    state = _build_state()
    state.psych.call_availability = "limited"
    question = "Abhi do minute free hain?"
    raw = "Haan, boliye. Bas jaldi kariyega."
    _, sig, _, _ = prepare_fast_speaking_turn(state, [], question)
    assert shape_reply(raw, sig.reply_scope, "hinglish") == raw
    state.psych.call_availability = "available"
    history = [{"role": "assistant", "content": "I am in a meeting."}]
    _, sig, _, _ = prepare_fast_speaking_turn(state, history, question)
    assert sig.reply_scope == "permission"
    assert shape_reply(raw, sig.reply_scope, "hinglish") == raw


def test_legacy_busy_mood_and_now_occupied_use_different_evidence():
    state = _build_state("warm_inbound", "busy_impatient_pro")
    old = state.model_dump()
    del old["psych"]["call_availability"]
    old["psych"]["initial_mood"] = "slightly_rushed"
    restored = type(state).model_validate(old)
    _, _, prompt, _ = prepare_fast_speaking_turn(restored, [], "Do you have a minute?")
    assert "You are available" in prompt and "You have little time" not in prompt
    assert "meeting mein jaa" not in prompt
    history = [{"role": "assistant", "content": "I'm in a meeting."}]
    _, _, prompt, _ = prepare_fast_speaking_turn(restored, history, "Can we talk now?")
    assert "At pickup:" not in prompt
    assert "occupied" in prompt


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
