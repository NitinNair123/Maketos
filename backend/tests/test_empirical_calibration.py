"""Unit tests for Empirical Calibration, Objection Persistence, Language-Safe Anchors, and Debrief Rounding."""

from app.engines.calibration import (
    get_calibration_profile,
    get_friction_anchors,
    get_monologue_word_threshold,
)
from app.engines.coaching_engine import _build_behind_the_curtain
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import generate_customer_world_state
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.rubric_scorer import apply_bounded_rubric_update, heuristic_rubric_fallback
from app.prompts.registry import COACHING_DEBRIEF_SYSTEM_TEMPLATE, PROMPT_SUITE_VERSION


def test_calibration_profile_loads_with_real_benchmarks():
    profile = get_calibration_profile()
    assert profile["profile_version"] == "2.0.0-large-scale-telephony"
    assert len(profile["dataset_sources"]) >= 3
    thresh = get_monologue_word_threshold()
    assert 50 <= thresh <= 85


def test_friction_anchors_respect_language_boundaries():
    en_anchors = get_friction_anchors("bargain_hunter", "english")
    assert len(en_anchors) >= 2
    assert all(not any(w in a.lower() for w in ("zyada", "bataiye", "hazaar", "karo")) for a in en_anchors)

    hi_anchors = get_friction_anchors("bargain_hunter", "hinglish")
    assert len(hi_anchors) >= 2


def test_hard_buyer_objection_persistence_and_combo_resolve():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="burned_past_buyer",
        voice_strategy_override="silent_dev",
        language_style="english",
        seed=11,
    )
    assert state.truth.convertibility == "hard_convertible"
    obj1 = state.truth.unresolved_misconceptions[0]

    # Single bare proof tag keeps misconception open on hard_convertible and adds progress cue
    state = apply_bounded_rubric_update(
        state,
        observed_tags=["addressed_misconception_with_proof"],
        resolved_misconceptions=[obj1],
    )
    assert obj1 in state.truth.unresolved_misconceptions
    assert state.truth.objection_progress.get(obj1) == 1

    sanitized = compile_disclosure_policy(state)
    assert any("probe once more" in o for o in sanitized.active_objections_to_press)

    # Second proof hit resolves it cleanly
    state = apply_bounded_rubric_update(
        state,
        observed_tags=["addressed_misconception_with_proof"],
        resolved_misconceptions=[obj1],
    )
    assert obj1 not in state.truth.unresolved_misconceptions

    # Proof paired with empathy/risk-reversal resolves immediately on first try
    if state.truth.unresolved_misconceptions:
        obj2 = state.truth.unresolved_misconceptions[0]
        state = apply_bounded_rubric_update(
            state,
            observed_tags=["addressed_misconception_with_proof", "offered_risk_reversal_or_value_defense"],
            resolved_misconceptions=[obj2],
        )
        assert obj2 not in state.truth.unresolved_misconceptions


def test_monologue_threshold_and_prompt_version():
    thresh = get_monologue_word_threshold()
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
        seed=3,
    )
    long_monologue = " ".join(["benefit"] * (thresh + 4))
    res = heuristic_rubric_fallback(long_monologue, state)
    assert "pitched_features_without_listening" in res["tags"]
    assert PROMPT_SUITE_VERSION == "v2.4.1-situational-continuity"
    assert "CHRONOLOGY & GROUNDING RULE" in COACHING_DEBRIEF_SYSTEM_TEMPLATE


def test_behind_the_curtain_rounds_reservation_prices():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
        seed=9,
    )
    state.price.current_reservation_price = 25754.6
    btc = _build_behind_the_curtain(state, [])
    bud = btc["budget_reality_vs_claim"]
    assert bud["final_reservation_price"] == 25755.0
    assert bud["initial_reservation_price"] == float(round(state.price.initial_reservation_price))
