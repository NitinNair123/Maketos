"""Tests for large-scale telephony empirical calibration and indistinguishable-from-human cadence."""

from app.engines.calibration import (
    get_calibration_profile,
    get_telephony_cadence,
    pick_turn_rhythm_directive,
)
from app.engines.conversation_engine import _clean_spoken_reply
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import generate_customer_world_state
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.prompts.registry import SPEAKER_SYSTEM_TEMPLATE


def _make_state(language_style: str = "hinglish"):
    return generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
        language_style=language_style,
        seed=17,
    )


def test_calibration_profile_v2_large_scale_telephony():
    profile = get_calibration_profile()
    assert profile["profile_version"] == "2.0.0-large-scale-telephony"

    source_names = [s.get("name", "") for s in profile.get("dataset_sources", [])]
    assert "AIxBlock/92k-real-world-call-center-scripts-english" in source_names

    aix_entry = next(
        s for s in profile["dataset_sources"] if s["name"] == "AIxBlock/92k-real-world-call-center-scripts-english"
    )
    assert aix_entry["available"] is True
    assert aix_entry["sample_count"] >= 500

    tc = get_telephony_cadence()
    for key in (
        "customer_word_p25",
        "customer_word_p50",
        "customer_word_p75",
        "customer_word_p90",
        "short_turn_rate",
        "backchannel_rate",
        "hesitation_rate",
        "question_rate",
        "micro_distractions",
        "human_rhythm_profiles",
    ):
        assert key in tc, f"Missing telephony_cadence key: {key}"

    assert tc["customer_word_p25"] <= tc["customer_word_p50"] <= tc["customer_word_p75"] <= tc["customer_word_p90"]
    assert 0.0 < tc["short_turn_rate"] < 1.0
    assert 0.0 <= tc["backchannel_rate"] < 1.0
    assert 0.0 <= tc["hesitation_rate"] < 1.0
    assert 0.0 <= tc["question_rate"] < 1.0
    assert set(tc["human_rhythm_profiles"].keys()) == {"ultra_short", "natural_fragment", "probing_pushback"}


def test_pick_turn_rhythm_directive_varies_and_stays_crisp_when_irritated():
    seen = {
        pick_turn_rhythm_directive(turn_index=i, emotion="skeptical", verbosity="moderate", language_style="english")
        for i in range(7)
    }
    assert len(seen) >= 3
    assert any("ultra_short" in d for d in seen)
    assert any("natural_fragment" in d for d in seen)
    assert any("probing_pushback" in d for d in seen)

    for i in range(6):
        d = pick_turn_rhythm_directive(
            turn_index=i,
            emotion="irritated_and_impatient",
            verbosity="talkative",
            language_style="hinglish",
        )
        assert "probing_pushback" not in d
        assert ("ultra_short" in d) or ("natural_fragment" in d)


def test_prompt_and_disclosure_barrier_include_human_rhythm():
    assert "HUMAN IMPERFECTION & ANTI-AI CADENCE" in SPEAKER_SYSTEM_TEMPLATE
    assert "NEVER summarize" in SPEAKER_SYSTEM_TEMPLATE

    state = _make_state("hinglish")
    sanitized = compile_disclosure_policy(state)
    assert "RHYTHM (" in sanitized.communication_rules


def test_clean_spoken_reply_strips_llm_cliches_preserves_speech():
    assert _clean_spoken_reply("That's a great question. What's the actual price?") == "What's the actual price?"
    assert _clean_spoken_reply("Certainly, I can listen for a minute.") == "I can listen for a minute."
    assert _clean_spoken_reply("Absolutely! Tell me the fee.") == "Tell me the fee."
    assert _clean_spoken_reply("I appreciate you explaining that clearly. Seedha rate batao.") == "Seedha rate batao."
    assert _clean_spoken_reply("As an AI, wait—price kya hai?") == "wait—price kya hai?"
    assert _clean_spoken_reply("**Hold on** —\n- Seedha point bataiye.") == "Hold on — Seedha point bataiye."

    # Normal Hinglish and English replies stay untouched
    hi_line = "Haan, wait—price ₹25,000 hai toh concrete proof kya hai?"
    en_line = "Hold on, why should I switch from my current setup?"
    assert _clean_spoken_reply(hi_line) == hi_line
    assert _clean_spoken_reply(en_line) == en_line
