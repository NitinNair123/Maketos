from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import filter_lead_card_for_trainee, generate_customer_world_state
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK


def test_disclosure_barrier_never_exposes_hidden_secrets():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="bargain_hunter",
        voice_strategy_override="silent_dev",
        seed=77,
    )
    # Set distinctive sentinel secret numbers
    state.price.hard_budget_cap = 27891.0
    state.truth.true_budget = 27891.0
    state.price.initial_reservation_price = 23456.0
    state.price.current_reservation_price = 23456.0
    state.truth.true_competitor_price = 6789.0
    state.truth.claimed_competitor_offer = 4100.0
    state.truth.claimed_budget = 14000.0

    sanitized = compile_disclosure_policy(state)
    dumped = sanitized.model_dump_json().replace(",", "")

    assert "27891" not in dumped
    assert "23456" not in dumped
    assert "6789" not in dumped
    assert "14000" in dumped
    assert "4100" in dumped
    assert "FORBIDDEN" in sanitized.closing_permission


def test_lead_card_filter_never_exposes_archetype_or_prices():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        seed=12,
    )
    for level in ("minimal", "basic", "detailed"):
        card = filter_lead_card_for_trainee(state, level)
        raw = str(card).lower()
        assert "reservation" not in raw
        assert "true_budget" not in raw
        assert "archetype" not in raw
        assert "bargain_hunter" not in raw


def test_live_price_reaction_preserves_disclosures_for_direct_questions_only():
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="bargain_hunter",
        voice_strategy_override="silent_dev",
        seed=77,
    )
    state.psych.call_type = "warm_inbound"
    state.psych.trust_score = 35
    state.price.budget_disclosure_style = "negotiating_lowball"
    state.truth.true_competitor_name = "Other"
    state.truth.claimed_competitor_offer = 17234.0
    state.truth.claimed_budget = 14567.0
    state.provider_mode = "gemini_live_webrtc"
    policy = compile_disclosure_policy(state)
    assert "own budget amount" in policy.budget_instruction
    assert "14,567" in policy.budget_instruction
    assert "asked to compare" in policy.competitor_claim_instruction
    assert "17,234" in policy.competitor_claim_instruction

    state.truth.claimed_budget = None
    for style in ("negotiating_lowball", "open"):
        state.price.budget_disclosure_style = style
        assert "own budget amount" in compile_disclosure_policy(state).budget_instruction

    state.price.budget_disclosure_style = "guarded"
    state.truth.claimed_competitor_offer = 30000.0
    guarded = compile_disclosure_policy(state)
    assert "Do NOT reveal" in guarded.budget_instruction
    assert "own spending limit" in guarded.budget_instruction
    assert "deflect naturally" not in guarded.budget_instruction
    assert "asked to compare" in guarded.competitor_claim_instruction
    state.price.budget_disclosure_style = "negotiating_lowball"
    state.psych.call_type = "cold_call"
    assert "Do NOT reveal" in compile_disclosure_policy(state).budget_instruction
    state.provider_mode = "gemini_sarvam_voice"
    state.psych.call_type = "warm_inbound"
    assert "budget or pricing" in compile_disclosure_policy(state).budget_instruction
