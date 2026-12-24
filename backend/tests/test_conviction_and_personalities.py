"""Tests for expanded 10-archetype personalities, 15 personas, ConvictionFlags, and anti-sycophancy guard."""

from app.engines.conversation_engine import _clean_spoken_reply, sanitize_streamed_chunk
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import ARCHETYPES, PERSONA_POOL, generate_customer_world_state
from app.engines.offer_parser import SyncTurnSignals
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.rubric_scorer import apply_bounded_rubric_update


def test_expanded_archetypes_and_persona_pool():
    assert len(ARCHETYPES) == 10
    assert len(PERSONA_POOL) == 15
    expected_new = {
        "committee_deferrer",
        "status_quo_loyalist",
        "friendly_time_waster",
        "hostile_cold_call",
        "analytical_comparer",
    }
    assert expected_new.issubset(set(ARCHETYPES.keys()))
    for key, arch in ARCHETYPES.items():
        assert arch.get("speaking_style"), f"Missing speaking_style for {key}"


def test_conviction_flags_block_high_trust_without_discovery_or_proof():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="quality_skeptic",
        difficulty="medium",
        voice_strategy_override="silent_dev",
        seed=7,
    )
    # Force high trust, high value, cleared misconceptions, fitting price, aligned authority —
    # STILL must stay blocked if need_discovered / value_proven / trainee_turns_completed are unmet!
    state.psych.trust_score = 90
    state.psych.perceived_value_score = 90
    state.truth.unresolved_misconceptions = []
    state.price.current_reservation_price = 30000.0
    state.authority.approval_required = False
    state = evaluate_pricing_and_gates(state, SyncTurnSignals(asked_to_close=True))
    assert state.psych.can_purchase_gate is False
    assert state.psych.deal_outcome != "purchased"

    barrier = compile_disclosure_policy(state)
    assert "FORBIDDEN" in barrier.closing_permission
    assert "real situation" in barrier.closing_permission
    assert "Speaking style:" in barrier.persona_summary

    # Now earn discovery + proof across 2 turns -> gate unlocks cleanly!
    state = apply_bounded_rubric_update(state, ["asked_relevant_discovery_question"])
    state = evaluate_pricing_and_gates(state, SyncTurnSignals())
    assert state.psych.can_purchase_gate is False  # value_proven & >= 2 turns still missing

    state = apply_bounded_rubric_update(state, ["addressed_misconception_with_proof"])
    state = evaluate_pricing_and_gates(state, SyncTurnSignals(asked_to_close=True))
    assert state.psych.conviction_flags.need_discovered is True
    assert state.psych.conviction_flags.value_proven is True
    assert state.psych.can_purchase_gate is True
    assert state.psych.deal_outcome == "purchased"


def test_anti_sycophancy_post_filter_blocks_premature_buy():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="friendly_time_waster",
        language_style="english",
        voice_strategy_override="silent_dev",
        seed=11,
    )
    assert state.psych.can_purchase_gate is False

    cleaned = _clean_spoken_reply("Okay fine, I'll buy it! Send me the payment link right now.", state)
    assert "payment link" not in cleaned.lower()
    assert "i'll buy" not in cleaned.lower()
    assert "situation" in cleaned.lower() or "not convinced" in cleaned.lower()

    stream_clean, aborted = sanitize_streamed_chunk("Sure, sign me up today!", state, is_first_chunk=True)
    assert aborted is True
    assert "sign me up" not in stream_clean.lower()
