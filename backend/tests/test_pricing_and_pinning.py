from app.engines.generator_engine import generate_customer_world_state
from app.engines.offer_parser import parse_sync_turn_signals
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.rubric_scorer import MAX_TRUST_STEP, apply_bounded_rubric_update


def test_bounded_rubric_clamps_extreme_deltas():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        seed=5,
    )
    start_trust = state.psych.trust_score
    state = apply_bounded_rubric_update(
        state,
        observed_tags=[
            "asked_relevant_discovery_question",
            "acknowledged_emotion_with_empathy",
            "addressed_misconception_with_proof",
        ],
    )
    assert state.psych.trust_score - start_trust == MAX_TRUST_STEP


def test_zero_lag_quality_buyer_suspicion_and_hard_cap():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        seed=9,
    )
    before_trust = state.psych.trust_score
    sig = parse_sync_turn_signals("Take it for ₹15,000 right now!", 25000.0)
    state = evaluate_pricing_and_gates(state, sig)

    assert state.psych.trust_score < before_trust
    assert "quality_buyer_discount_suspicion" in state.coaching_flags
    assert state.price.current_reservation_price <= state.price.hard_budget_cap


def test_pinned_voice_remains_constant_across_turns():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        voice_strategy_override="silent_dev",
        seed=21,
    )
    initial_voice = state.pinned_voice.model_copy()
    sig = parse_sync_turn_signals("Switch to English please—what do you think of ₹23,000?", 25000.0)
    state = evaluate_pricing_and_gates(state, sig)
    assert state.pinned_voice == initial_voice
