"""Deterministic Pricing, Suspicion, Close-Gate & Hang-Up Autonomy Engine.

Runs synchronously in <1ms before the customer speaks (using SyncTurnSignals from offer_parser.py)
AND re-evaluates after async rubric updates—eliminating 1-turn price-reaction lag.
"""

from app.engines.cognitive_buyer import evaluate_cognitive_decision
from app.engines.offer_parser import SyncTurnSignals
from app.models.domain import CustomerWorldState


TERMINAL_OUTCOMES = ("deferred_followup", "purchased", "hung_up", "disqualified_cleanly")


def derive_emotion_from_psych(trust: int, patience: int, value: int, initial_mood: str) -> str:
    """Smooth 12-state mood gradient across (patience, trust, value)."""
    if patience <= 0:
        return "done_hanging_up"
    if patience < 20 or (patience < 38 and trust < 18):
        return "frustrated_ready_to_end"
    if patience < 32 or (patience < 46 and trust < 25):
        return "irritated_and_impatient"
    if patience < 46 and trust < 58:
        return "mildly_annoyed"
    if trust < 25:
        return "suspicious_and_defensive"
    if trust < 38:
        return "skeptical_and_probing"
    if trust >= 76 and value >= 72:
        return "convinced_and_engaged"
    if trust >= 68 and value >= 62:
        return "impressed_and_leaning_in"
    if trust >= 58:
        return "interested_but_careful"
    if trust >= 48 and value >= 46:
        return "curious_and_warming_up"
    return "guarded_but_listening"


def evaluate_pricing_and_gates(
    state: CustomerWorldState,
    signals: SyncTurnSignals,
    *, refresh: bool = False,
) -> CustomerWorldState:
    price = state.price
    truth = state.truth
    psych = state.psych
    authority = state.authority
    initial_trust, initial_patience = psych.trust_score, psych.patience_score
    previous_emotion = psych.current_emotion

    # Preserve already-finalized terminal outcomes (prevents slow rubric re-eval from regressing purchased/disqualified!)
    if psych.deal_outcome in TERMINAL_OUTCOMES:
        value_shift = (psych.perceived_value_score - 45) * 0.0045
        trust_shift = (psych.trust_score - 45) * 0.0025
        computed_res = price.initial_reservation_price * (1.0 + value_shift + trust_shift)
        floor_price = min(price.initial_reservation_price * 0.85, price.expected_price * 0.85)
        price.current_reservation_price = round(
            min(price.hard_budget_cap, max(floor_price, computed_res)),
            2,
        )
        return state

    # 1. Context-Aware Interruption & Disrespect Penalties (Pre-Speech Sync)
    if signals.interrupted_customer:
        psych.interruption_count += 1
        style = signals.interruption_style
        if style == "polite":
            # Polite/clarifying interruptions don't harm mood unless excessive (3rd+)
            if psych.interruption_count >= 3:
                psych.patience_score = max(0, psych.patience_score - 4)
        elif style == "neutral":
            if psych.interruption_count == 1:
                psych.patience_score = max(0, psych.patience_score - 4)
            else:
                penalty = 8 + min(8, psych.interruption_count * 2)
                psych.patience_score = max(0, psych.patience_score - penalty)
                psych.trust_score = max(0, psych.trust_score - 2)
                if "interrupted_customer_repeatedly" not in state.coaching_flags and psych.interruption_count >= 3:
                    state.coaching_flags.append("interrupted_customer_repeatedly")
        else:
            # "abrupt" or direct unit-test SyncTurnSignals(interrupted_customer=True)
            penalty = 12 + min(12, psych.interruption_count * 3)
            psych.patience_score = max(0, psych.patience_score - penalty)
            psych.trust_score = max(0, psych.trust_score - 5)
            if "interrupted_customer_repeatedly" not in state.coaching_flags and psych.interruption_count >= 2:
                state.coaching_flags.append("interrupted_customer_repeatedly")

    if signals.explicit_call_end_requested:
        psych.patience_score = 0
        psych.should_hangup_gate = True
        psych.can_purchase_gate = False
        psych.deal_outcome = "hung_up"
        psych.current_emotion = "done_hanging_up"
        return state

    if signals.severe_disrespect_or_spam_push:
        psych.patience_score = 0
        psych.trust_score = max(0, psych.trust_score - 30)
        if "rude_or_aggressive_pressure" not in state.coaching_flags:
            state.coaching_flags.append("rude_or_aggressive_pressure")

    if signals.admitted_time_wasting:
        psych.patience_score = max(0, psych.patience_score - 22)
        psych.trust_score = max(0, psych.trust_score - 15)

    if signals.off_topic_or_trolling:
        psych.patience_score = max(0, psych.patience_score - 22)
        psych.trust_score = max(0, psych.trust_score - 10)

    # Pressure instead of a requested detail costs patience, increasingly on repetition.
    if signals.ignored_buyer_question:
        repeated = signals.ignored_buyer_question >= 2
        psych.patience_score = max(0, psych.patience_score - (12 if repeated else 5))
        if repeated:
            psych.trust_score = max(0, psych.trust_score - 5)
            if "ignored_buyer_question" not in state.coaching_flags:
                state.coaching_flags.append("ignored_buyer_question")

    # 1b. Polite walk-away: 2nd insistence closes gracefully on ANY buyer
    if (
        signals.polite_disqualification_exit
        and (signals.prior_polite_exit_count >= 1 or signals.final_farewell)
        and "rude_or_aggressive_pressure" not in state.coaching_flags
    ):
        psych.deal_outcome = "disqualified_cleanly"
        psych.can_purchase_gate = False
        psych.should_hangup_gate = False
        if (
            truth.convertibility == "unconvertible_bad_fit"
            and "cleanly_disqualified_bad_lead" not in state.coaching_flags
        ):
            state.coaching_flags.append("cleanly_disqualified_bad_lead")
        psych.current_emotion = "respectful_appreciative"
        return state

    # 1c. Verbatim repeat / bot-spam penalty (unless closing politely above)
    if not signals.polite_disqualification_exit:
        if signals.consecutive_repeat_count == 1:
            psych.patience_score = max(0, psych.patience_score - 18)
            psych.trust_score = max(0, psych.trust_score - 6)
        elif signals.consecutive_repeat_count >= 2:
            psych.patience_score = 0
            psych.trust_score = max(0, psych.trust_score - 15)
            if "repeated_bot_like_script" not in state.coaching_flags:
                state.coaching_flags.append("repeated_bot_like_script")

    # 2. Immediate Price Offer & Discount Suspicion Check
    if signals.offered_price is not None:
        if price.lowest_rep_offered_price is None or signals.offered_price < price.lowest_rep_offered_price:
            price.lowest_rep_offered_price = signals.offered_price

        discount_pct = (price.product_selling_price - signals.offered_price) / max(1.0, price.product_selling_price)
        if discount_pct > 0.15 and psych.perceived_value_score < 55:
            if "premature_discount_before_value" not in state.coaching_flags:
                state.coaching_flags.append("premature_discount_before_value")

        if price.buyer_value_orientation == "quality_conscious" and discount_pct >= 0.25 and psych.perceived_value_score < 65:
            psych.trust_score = max(0, psych.trust_score - 16)
            psych.perceived_value_score = max(0, psych.perceived_value_score - 12)
            if "quality_buyer_discount_suspicion" not in state.coaching_flags:
                state.coaching_flags.append("quality_buyer_discount_suspicion")

    # 3. Dynamic Reservation Price Calculation (Strictly bounded by hard_budget_cap)
    value_shift = (psych.perceived_value_score - 45) * 0.0045
    trust_shift = (psych.trust_score - 45) * 0.0025
    computed_res = price.initial_reservation_price * (1.0 + value_shift + trust_shift)
    floor_price = min(price.initial_reservation_price * 0.85, price.expected_price * 0.85)
    price.current_reservation_price = round(
        min(price.hard_budget_cap, max(floor_price, computed_res)),
        2,
    )

    # 4. Polite Disqualification of Unconvertible Bad-Fit Leads
    if (
        truth.convertibility == "unconvertible_bad_fit"
        and signals.polite_disqualification_exit
        and "rude_or_aggressive_pressure" not in state.coaching_flags
    ):
        psych.deal_outcome = "disqualified_cleanly"
        psych.can_purchase_gate = False
        psych.should_hangup_gate = False
        if "cleanly_disqualified_bad_lead" not in state.coaching_flags:
            state.coaching_flags.append("cleanly_disqualified_bad_lead")
        psych.current_emotion = "respectful_appreciative"
        return state

    # 5. Customer Autonomy Hang-Up Gate
    if psych.patience_score <= 0:
        psych.should_hangup_gate = True
        psych.can_purchase_gate = False
        psych.deal_outcome = "hung_up"
        psych.current_emotion = "done_hanging_up"
        return state

    # 6. Hard Purchase Gate (Speaking LLM cannot agree to buy unless this flips True)
    effective_price = (
        signals.offered_price
        or price.lowest_rep_offered_price
        or price.product_selling_price
    )

    flags = psych.conviction_flags
    if truth.convertibility == "unconvertible_bad_fit":
        psych.can_purchase_gate = False
        flags.objections_resolved = len(truth.unresolved_misconceptions) == 0
        flags.price_accepted = effective_price <= price.current_reservation_price
        flags.authority_aligned = (not authority.approval_required) or authority.approval_addressed or authority.uses_authority_as_fake_excuse
    else:
        # Calibrated thresholds: convertible (64/58), hard_convertible (74/68, aligned with convinced_and_engaged)
        required_trust = 64 if truth.convertibility == "convertible" else 74
        required_value = 58 if truth.convertibility == "convertible" else 68
        misconceptions_resolved = len(truth.unresolved_misconceptions) == 0
        price_fits = effective_price <= price.current_reservation_price
        authority_ok = (not authority.approval_required) or authority.approval_addressed or authority.uses_authority_as_fake_excuse

        flags.objections_resolved = misconceptions_resolved
        flags.price_accepted = price_fits
        flags.authority_aligned = authority_ok

        risk_required = truth.convertibility == "hard_convertible" or psych.archetype_key in (
            "burned_past_buyer",
            "hostile_cold_call",
            "committee_deferrer",
        )
        risk_ok = (not risk_required) or flags.risk_addressed
        turns_ok = flags.trainee_turns_completed >= 2

        psych.can_purchase_gate = evaluate_cognitive_decision(
            state,
            signals,
            effective_price,
            required_trust=required_trust,
            required_value=required_value,
            risk_required=risk_required,
            price_fits=price_fits,
            authority_ok=authority_ok,
            misconceptions_resolved=misconceptions_resolved,
            turns_ok=turns_ok,
        )

        if psych.can_purchase_gate and signals.asked_to_close:
            psych.deal_outcome = "purchased"

    psych.current_emotion = derive_emotion_from_psych(
        psych.trust_score, psych.patience_score, psych.perceived_value_score, psych.initial_mood
    )
    # Only a real exchange changes short-term friction. The rubric refresh
    # can adjust underlying trust, but never constitutes another conversation.
    if not refresh and psych.deal_outcome == "in_progress":
        friction = psych.conversational_friction
        if signals.ignored_buyer_question or signals.buyer_move == "boundary":
            friction += 2 if signals.ignored_buyer_question >= 2 else 1
        elif signals.buyer_reaction == "pressed":
            friction += 1
        elif signals.interrupted_customer and signals.interruption_style == "abrupt":
            friction += 1
        elif signals.buyer_reaction == "repair":
            friction -= 1
        elif signals.buyer_move == "absorb":
            friction -= 2
        elif signals.buyer_move in ("repair", "answer", "evaluate", "review"):
            friction -= 1
        psych.conversational_friction = min(3, max(0, friction))
    # Limit sudden warming. Negative signals and terminal decisions remain immediate.
    warmth = ("suspicious_and_defensive", "skeptical_and_probing", "guarded_but_listening",
              "curious_and_warming_up", "interested_but_careful", "impressed_and_leaning_in",
              "convinced_and_engaged")
    if (psych.deal_outcome == "in_progress" and previous_emotion in warmth
            and psych.current_emotion in warmth and not psych.can_purchase_gate):
        psych.current_emotion = warmth[min(warmth.index(previous_emotion) + (0 if refresh else 1),
                                           warmth.index(psych.current_emotion))]
    if (psych.deal_outcome == "in_progress" and not psych.can_purchase_gate
            and psych.current_emotion in warmth):
        # A push to pay cannot itself make a guarded buyer warmer.
        if signals.buyer_reaction == "pressed" and previous_emotion in warmth:
            psych.current_emotion = warmth[min(warmth.index(previous_emotion), warmth.index(psych.current_emotion))]
        if psych.conversational_friction >= 2:
            psych.current_emotion = "mildly_annoyed"
        elif psych.conversational_friction:
            psych.current_emotion = warmth[min(2, warmth.index(psych.current_emotion))]
        elif previous_emotion in ("mildly_annoyed", "irritated_and_impatient", "frustrated_ready_to_end"):
            psych.current_emotion = previous_emotion if refresh else warmth[min(2, warmth.index(psych.current_emotion))]
    # A low initial trust score is not itself a new offense. Preserve a guarded
    # opening through a neutral first exchange, while retaining real penalties,
    # inherently hostile personas, and low-patience reactions.
    if (
        previous_emotion in ("guarded", "guarded_but_listening")
        and psych.current_emotion == "suspicious_and_defensive"
        and psych.conviction_flags.trainee_turns_completed <= 1
        and psych.archetype_key != "hostile_cold_call"
        and psych.trust_score >= initial_trust
        and psych.patience_score >= initial_patience
        and not signals.asked_to_close
        and signals.buyer_reaction != "pressed"
        and not signals.interrupted_customer
        and signals.offered_price is None
        and not signals.off_topic_or_trolling
        and not signals.admitted_time_wasting
        and not signals.severe_disrespect_or_spam_push
        and not signals.consecutive_repeat_count
    ):
        psych.current_emotion = "guarded_but_listening"
    return state
