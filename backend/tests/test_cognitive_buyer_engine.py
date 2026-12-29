"""Tests for the Computational Cognitive Buyer Engine:
- Bayesian POMDP belief-state updating & contradiction unlatching
- Kahneman Prospect Theory (loss aversion) & compensatory MAUT trade-offs
- Bayesian Theory of Mind (ToM) & Costly Honesty signaling
- Dual-Process System-1 / System-2 cognitive load gating
- Sanitized disclosure barrier zero-leak guard
"""

from app.engines.cognitive_buyer import (
    detect_costly_honesty_signal,
    evaluate_cognitive_decision,
    get_cognitive_profile,
    update_cognitive_beliefs,
)
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import generate_customer_world_state
from app.engines.offer_parser import SyncTurnSignals
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.rubric_scorer import apply_bounded_rubric_update


def _make_state(archetype_key: str = "quality_skeptic", language_style: str = "english"):
    return generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override=archetype_key,
        difficulty="medium",
        language_style=language_style,
        voice_strategy_override="silent_dev",
        seed=17,
    )


def test_bayesian_pomdp_continuous_prism_update_and_rag_uncertainty_collapse():
    state = _make_state("quality_skeptic")
    prior_mean = state.psych.cognitive.value_certainty.mean
    prior_unc = state.psych.cognitive.value_certainty.uncertainty

    # Sub-threshold Prism probability (0.48) STILL nudges belief state continuously!
    state = update_cognitive_beliefs(
        state,
        observed_tags=[],
        prism_scores={"addressed_misconception_with_proof": 0.48},
    )
    assert state.psych.cognitive.value_certainty.mean > prior_mean
    assert state.psych.cognitive.value_certainty.uncertainty < prior_unc

    mid_unc = state.psych.cognitive.value_certainty.uncertainty
    # RAG-confirmed proof collapses epistemic uncertainty dramatically
    state = update_cognitive_beliefs(state, observed_tags=[], rag_status="confirmed")
    assert state.psych.cognitive.value_certainty.uncertainty < mid_unc * 0.80


def test_contradiction_and_fake_guarantee_unlatch_sticky_conviction_flags():
    state = _make_state("quality_skeptic")
    state.psych.trust_score = 80
    state.psych.perceived_value_score = 78
    state.truth.unresolved_misconceptions = []
    state.price.current_reservation_price = 30000.0
    state.authority.approval_required = False
    state.psych.conviction_flags.trainee_turns_completed = 3
    state.psych.conviction_flags.need_discovered = True
    state.psych.conviction_flags.value_proven = True
    state.psych.conviction_flags.risk_addressed = True
    state.psych.cognitive.need_alignment.mean = 0.78
    state.psych.cognitive.value_certainty.mean = 0.80
    state.psych.cognitive.value_certainty.uncertainty = 0.22
    state.psych.cognitive.risk_safety.mean = 0.72
    state.psych.cognitive.risk_safety.uncertainty = 0.24
    state.psych.cognitive.advisor_posterior = 0.65

    state = evaluate_pricing_and_gates(state, SyncTurnSignals())
    assert state.psych.can_purchase_gate is True

    # Fake exaggerated guarantee + RAG mismatch collapses credibility & unlatches flags
    state = apply_bounded_rubric_update(
        state,
        observed_tags=["made_unverified_exaggerated_guarantee"],
        rag_status="mismatch",
        rep_text="We offer a 100% guarantee of top 100 rank!",
    )
    state = evaluate_pricing_and_gates(state, SyncTurnSignals())
    assert state.psych.cognitive.advisor_posterior < 0.20
    assert state.psych.can_purchase_gate is False
    assert state.psych.conviction_flags.risk_addressed is False


def test_prospect_theory_loss_aversion_and_compensatory_urgent_unlock():
    burned = _make_state("burned_past_buyer")
    urgent = _make_state("urgent_switcher")
    assert get_cognitive_profile("burned_past_buyer").loss_aversion > get_cognitive_profile("urgent_switcher").loss_aversion

    # Give urgent buyer strong value, discovery, costly honesty, and fitting price —
    # trust is 61 (below rigid 64!), yet compensatory utility + ToM unlocks cleanly
    urgent.psych.trust_score = 61
    urgent.psych.perceived_value_score = 74
    urgent.truth.unresolved_misconceptions = []
    urgent.truth.convertibility = "convertible"
    urgent.price.current_reservation_price = 28000.0
    urgent.price.comfortable_price = 27000.0
    urgent.authority.approval_required = False
    urgent.psych.conviction_flags.trainee_turns_completed = 3
    urgent.psych.conviction_flags.need_discovered = True
    urgent.psych.conviction_flags.value_proven = True
    urgent.psych.cognitive.need_alignment.mean = 0.85
    urgent.psych.cognitive.value_certainty.mean = 0.88
    urgent.psych.cognitive.value_certainty.uncertainty = 0.18
    urgent.psych.cognitive.risk_safety.mean = 0.72
    urgent.psych.cognitive.risk_safety.uncertainty = 0.22
    urgent.psych.cognitive.advisor_posterior = 0.78

    unlocked = evaluate_cognitive_decision(
        urgent,
        SyncTurnSignals(),
        25000.0,
        required_trust=64,
        required_value=58,
        risk_required=False,
        price_fits=True,
        authority_ok=True,
        misconceptions_resolved=True,
        turns_ok=True,
    )
    assert unlocked is True
    assert urgent.psych.cognitive.net_utility >= get_cognitive_profile("urgent_switcher").buy_threshold

    # Same unresolved risk hits burned_past_buyer net_utility much harder than urgent_switcher
    burned.psych.cognitive.risk_safety.mean = 0.20
    burned.psych.cognitive.risk_safety.uncertainty = 0.65
    evaluate_cognitive_decision(
        burned, SyncTurnSignals(), 25000.0,
        required_trust=64, required_value=58, risk_required=True,
        price_fits=True, authority_ok=True, misconceptions_resolved=False, turns_ok=True,
    )
    assert burned.psych.cognitive.net_utility < -0.25


def test_bayesian_tom_costly_honesty_vs_fake_scarcity():
    honest_line = "Honestly, if you only have two reps right now, our annual team plan might be overkill for you."
    scarcity_line = "Honestly buy right now, this expires in 5 minutes and it's a 100% guarantee!"
    assert detect_costly_honesty_signal(honest_line) is True
    assert detect_costly_honesty_signal(scarcity_line) is False

    state = _make_state("analytical_comparer")
    prior_tom = state.psych.cognitive.advisor_posterior
    state = apply_bounded_rubric_update(state, observed_tags=[], rep_text=honest_line)
    assert state.psych.cognitive.advisor_posterior > prior_tom + 0.15
    assert state.psych.cognitive.costly_honesty_observed == 1

    post_honest = state.psych.cognitive.advisor_posterior
    state = apply_bounded_rubric_update(
        state,
        observed_tags=["pushed_after_boundary_set"],
        rep_text=scarcity_line,
    )
    assert state.psych.cognitive.advisor_posterior < post_honest - 0.18


def test_dual_process_system1_load_attenuates_dense_monologue():
    overloaded = _make_state("hostile_cold_call")
    overloaded.psych.patience_score = 32
    overloaded.psych.conversational_friction = 2
    calm = _make_state("hostile_cold_call")
    calm.psych.patience_score = 80
    calm.psych.conversational_friction = 0

    monologue = " ".join(["feature"] * 44)
    update_cognitive_beliefs(
        overloaded,
        observed_tags=["addressed_misconception_with_proof"],
        prism_scores={"addressed_misconception_with_proof": 0.90},
        rep_text=monologue,
        situation="driving",
    )
    update_cognitive_beliefs(
        calm,
        observed_tags=["addressed_misconception_with_proof"],
        prism_scores={"addressed_misconception_with_proof": 0.90},
        rep_text=monologue,
        situation=None,
    )
    assert overloaded.psych.cognitive.system_mode == "system1_overloaded"
    assert overloaded.psych.cognitive.value_certainty.mean < calm.psych.cognitive.value_certainty.mean


def test_disclosure_barrier_cognitive_cues_leak_zero_internal_fields():
    state = _make_state("burned_past_buyer")
    state.psych.cognitive.system_mode = "system1_overloaded"
    state.psych.cognitive.advisor_posterior = 0.78
    barrier = compile_disclosure_policy(state)
    tone = barrier.current_emotion_and_tone.lower()
    assert "attention is overloaded" in tone
    assert "straight-talking advisor" in tone
    for secret in ("advisor_posterior", "net_utility", "cognitive_load", "0.78", "system1_overloaded"):
        assert secret not in tone
