"""Information-Barrier Disclosure Policy Compiler.

Guarantees that raw hidden secrets (true_budget, hard_budget_cap, initial_reservation_price,
true_competitor_price, unconvertible_reason, raw internal scores) NEVER enter the Speaking LLM's prompt context.
"""

import re
from app.engines.calibration import get_friction_anchors
from app.engines.languages import get_language_spec
from app.engines.spoken_brief import concern_cue, enquiry_cue
from app.models.domain import CallAvailability, CustomerWorldState, SanitizedSpeakerPromptState


_PICKUP_CUES: dict[CallAvailability, str] = {
    "available": (
        "You are available. Take the call at a normal pace. If asked for a minute, "
        "just acknowledge or ask who it is if unclear. No time limit or demand for speed."
    ),
    "distracted": (
        "You were looking at something else. Take a beat to tune in, then listen normally. "
        "You have time. Leave the distraction unspoken."
    ),
    "limited": (
        "You want to get back to what you paused. Listen for the point in a relaxed voice. "
        "Keep it brief. Only if relevant, hint at the constraint once, in passing. "
        "Let an interesting detail hold your attention."
    ),
}


def _safe_prompt_text(text: str, max_len: int = 220) -> str:
    """Strip newlines and prompt-section delimiters from dynamic fields."""
    cleaned = re.sub(r"[\r\n\t]+", " ", text or "").strip()
    cleaned = re.sub(r"={3,}|<\/?[a-z_]+>", "", cleaned, flags=re.I).strip()
    return cleaned[:max_len]


def _qualitative_patience_cue(patience_score: int) -> str:
    if patience_score <= 0:
        return "completely out of patience and ending the call"
    if patience_score < 25:
        return "visibly irritated and close to hanging up"
    if patience_score < 45:
        return "quick to lose interest in vague claims"
    if patience_score < 70:
        return "measured and attentive if kept relevant"
    return "patient and willing to hear details"


def compile_disclosure_policy(
    state: CustomerWorldState,
    current_rep_offer: float | None = None,
    relationship_memory: list[dict] | None = None,
    interrupted_this_turn: bool = False,
    interruption_style: str = "none",
    customer_interrupted_trainee: bool = False,
    shared_document_context: str = "",
    caller_utterance: str = "",
    at_pickup: bool = True,
) -> SanitizedSpeakerPromptState:
    identity = state.identity
    self_mem = state.self_memory
    price = state.price
    truth = state.truth
    authority = state.authority
    psych = state.psych

    native_voice = state.provider_mode in {"gemini_live_webrtc", "gemini_duplex_webrtc"}

    # 1. Persona Summary (Public & experiential traits + product list price, NO raw financial ceilings)
    list_price_int = int(round(price.product_selling_price))
    is_cold_call_opening = (
        psych.call_type == "cold_call" and not relationship_memory and psych.conviction_flags.trainee_turns_completed < 2
    )
    if relationship_memory:
        enquiry_clause = "You recognize this caller from a previous conversation. Use only remembered commitments. "
    elif is_cold_call_opening:
        enquiry_clause = (
            "What you enquired about: None — unsolicited cold call from an unknown number. "
        )
    elif psych.call_type == "cold_call":
        enquiry_clause = "This began as an unsolicited call. You did not enquire. Remember what the caller has since explained. "
    else:
        cue = enquiry_cue(identity.known_requirement, caller=caller_utterance, live=native_voice)
        enquiry_clause = (
            f"What you enquired about: {_safe_prompt_text(cue, 180)} Source: {_safe_prompt_text(identity.lead_source, 140)} "
            f"(public list price: ₹{list_price_int:,}). "
        )
    persona_summary = (
        f"Name: {_safe_prompt_text(identity.full_name, 80)}, {identity.age}, "
        f"{_safe_prompt_text(identity.profession, 100)} in {_safe_prompt_text(identity.city, 60)}. "
        f"{enquiry_clause}"
        f"Use {state.pinned_voice.gender} grammatical agreement when referring to yourself. "
        f"Personality: {', '.join(psych.permanent_personality)}. "
        f"Speaking style: {_safe_prompt_text(identity.speaking_style, 140)}. "
        f"Category familiarity: {psych.knowledge_profile.replace('_', ' ')}. "
        f"Past experience: {_safe_prompt_text(truth.past_purchase_experience, 200)}"
    )

    # 1b. Grounded Persona Self-Memory (prevents persona forgetting who they are or contradicting backstory!)
    mem_parts = []
    if self_mem.buying_for:
        mem_parts.append(f"Buying for: {_safe_prompt_text(self_mem.buying_for, 140)}")
    if self_mem.current_situation:
        mem_parts.append(f"Current situation: {_safe_prompt_text(self_mem.current_situation, 180)}")
    if self_mem.specific_pain_point:
        mem_parts.append(f"Main pain point: {_safe_prompt_text(concern_cue(self_mem.specific_pain_point), 180)}")
    routine = self_mem.usual_schedule or self_mem.daily_context
    if routine:
        mem_parts.append(f"Usual routine, separate from right now: {_safe_prompt_text(routine, 160)}")
    if at_pickup and self_mem.usual_schedule and not relationship_memory:
        mem_parts.append(f"Private setting: {_safe_prompt_text(self_mem.daily_context, 160)}")
    if self_mem.family_or_team_context:
        mem_parts.append(f"Family/team context: {_safe_prompt_text(self_mem.family_or_team_context, 160)}")
    if self_mem.current_alternative_used:
        mem_parts.append(f"Currently using: {_safe_prompt_text(self_mem.current_alternative_used, 160)}")
    if self_mem.personal_facts_disclosed:
        disclosed = "; ".join(_safe_prompt_text(f, 120) for f in self_mem.personal_facts_disclosed[-8:])
        mem_parts.append(f"Personal details you already mentioned aloud (NEVER contradict): {disclosed}")
    self_memory_summary = " | ".join(mem_parts) if mem_parts else "Evaluating this offering carefully for your needs."

    # 1c. Cross-Call Relationship Memory (populated on Follow-Up calls; NEVER leaks hidden budget ceilings)
    rel_parts: list[str] = []
    for entry in (relationship_memory or [])[-3:]:
        if isinstance(entry, dict) and entry.get("summary_text"):
            rel_parts.append(_safe_prompt_text(str(entry["summary_text"]), 200))
    relationship_memory_summary = (
        " ".join(rel_parts)
        if rel_parts
        else "First call with this salesperson — you have not spoken to them before."
    )

    # 2. Communication Style Directive (Strict language enforcement across 11 Indian languages, NO canned sales lines!)
    lang_directive = get_language_spec(psych.language_style).prompt_directive
    len_directive = {
        "blunt_short": "Economical. Often a word or a phrase. Elaborate only when it matters to you.",
        "moderate": "Usually one short thought. Let a simple answer stand.",
        "talkative": "When engaged, volunteer one related personal detail. Sometimes just say yes or no.",
    }[psych.verbosity]
    if psych.directness == "direct":
        len_directive += " Put your actual answer first. State limits plainly."
    else:
        len_directive += " Soften refusals without implying consent. Polite interest is not commitment."
    if not relationship_memory and not psych.conviction_flags.trainee_turns_completed:
        len_directive += {
            "curious": " Give an interesting detail a chance to draw you in.",
            "focused": " Listen for the purpose before volunteering anything.",
            "skeptical": " Reserve judgment until you hear something specific.",
            "cautious": " Establish who is calling before revealing personal details.",
        }.get(psych.initial_mood, "")
    anchors = get_friction_anchors(psych.archetype_key, psych.language_style)
    anchor_cue = ""
    # The phone speaker was repeating example objections verbatim, even
    # after the caller had already answered them. Use the buyer's own facts.
    phone = state.provider_mode == "gemini_sarvam_voice" and psych.language_style in {"hindi", "hinglish"}
    # The executive examples invent meetings and countdowns regardless of this call.
    if (
        anchors and psych.archetype_key != "busy_impatient_pro"
        and not is_cold_call_opening and not phone and not native_voice
    ):
        quoted = " | ".join(f'"{a}"' for a in anchors)
        anchor_cue = f" Natural friction style anchors (adapt freely, never repeat verbatim): {quoted}."
    communication_rules = (
        f"{lang_directive} RHYTHM (personal): {len_directive}{anchor_cue} "
        "Use your own everyday words. Leave the product name out, even when the caller says it. "
        "Use a pronoun or a short common noun. Name it only to identify or distinguish options when asked. "
        "Leave private notes unspoken. Keep the seller's hours separate from yours. A worry is not a prediction."
    )
    if is_cold_call_opening:
        communication_rules += (
            " UNSOLICITED COLD CALL: You did NOT request this call and do NOT know the caller's product until they tell you. "
            "NEVER say their product name before they do. Decide whether to hear them out based on the introduction. "
            "Stay curious or wary according to the introduction."
        )
    if psych.trust_score < 30 or psych.patience_score < 45:
        communication_rules += (
            " You are annoyed/guarded right now: DO NOT indulge off-topic trivia, directions, or general chat"
            " — shut it down in <=12 words and demand they get to the point or end the call."
        )

    if at_pickup:
        communication_rules += (
            f" At pickup: {_PICKUP_CUES[psych.call_availability]} "
            "A request for a minute is a courtesy. Never echo the duration, invent a deadline "
            "or order the caller to hurry. Respect any later change you already stated."
        )

    # 3. Sanitized Budget Instruction (NEVER leaks true_budget / hard_budget_cap / reservation_price
    #    AND NEVER contradicts an already-stated claimed_budget mid-call!)
    # Live 1 keeps a single instruction for the whole call. A fee-fit question
    # must not simultaneously require revealing an anchor and withholding it.
    live = state.provider_mode == "gemini_live_webrtc"
    budget_question = "If asked for your own budget amount" if live else "If asked about budget or pricing"
    if truth.claimed_budget is not None:
        claimed = int(round(truth.claimed_budget))
        if psych.trust_score >= 70 and price.budget_disclosure_style != "negotiating_lowball":
            budget_inst = (
                f"Earlier you anchored your budget around ₹{claimed:,}. NEVER deny or contradict that figure—"
                f"if asked, acknowledge you initially wanted to stay around ₹{claimed:,}, though you could consider "
                "stretching slightly if the value is clearly proven."
            )
        else:
            budget_inst = (
                f"{budget_question}, stay consistent that you were looking around ₹{claimed:,} "
                "and were not planning to stretch beyond that unless convinced."
            )
    elif price.budget_disclosure_style == "guarded" and psych.trust_score < 70:
        if live:
            budget_inst = (
                "Do NOT reveal any personal budget number. Only if asked for your own spending limit, "
                "say what would make it worth paying for."
            )
        else:
            budget_inst = (
                "Do NOT reveal any budget number. If asked your budget, deflect naturally: "
                "say it depends on whether their offering is actually worth it."
            )
    elif price.budget_disclosure_style == "negotiating_lowball":
        lowball = int(round(price.expected_price * 0.85))
        budget_inst = (
            f"{budget_question}, state firmly that you were looking around ₹{lowball:,} "
            "and were not planning to stretch beyond that unless convinced."
        )
    elif price.budget_disclosure_style == "open" or psych.trust_score >= 70:
        comfort = int(round(price.comfortable_price))
        opening = budget_question if live else "If asked about budget"
        budget_inst = f"{opening}, you can mention you ideally wanted to stay near ₹{comfort:,}."
    else:
        exp = int(round(price.expected_price))
        budget_inst = f"You feel an offering in this category should reasonably cost around ₹{exp:,}."

    # 4. Sanitized Competitor Claim Instruction (Exposes bluff/claimed price, NEVER true_competitor_price)
    comp_name = _safe_prompt_text(truth.true_competitor_name or "", 80)
    comparison = "Only if asked to compare alternatives" if live else "Only when price or alternatives come up"
    if truth.claimed_competitor_offer and comp_name:
        comp_amt = int(round(truth.claimed_competitor_offer))
        if truth.claimed_competitor_offer < price.product_selling_price:
            competitor_inst = (
                f"{comparison}, you can mention that {comp_name} "
                f"has an option around ₹{comp_amt:,}, which is cheaper."
            )
        else:
            if not live:
                comparison = "Only when comparing options or quality"
            competitor_inst = (
                f"{comparison}, you can mention that {comp_name} "
                f"charges around ₹{comp_amt:,} — more expensive, yes, but they have a well-known brand, so you're skeptical "
                f"whether this ₹{list_price_int:,} option is actually as reliable."
            )
    elif comp_name:
        competitor_inst = f"When comparing options, you are also looking at {comp_name} and want real differentiation."
    else:
        competitor_inst = "You are comparing market alternatives and skeptical of generic marketing claims."

    # The first cold exchange has no basis for a personal price anchor.
    # Preserve any commitment already made, including on follow-up calls.
    if is_cold_call_opening and truth.claimed_budget is None:
        budget_inst = "Do NOT reveal any budget number or estimate a price on this unsolicited opening. "
        if live:
            budget_inst += "You can judge a quoted fee using what the caller has explained."
        else:
            budget_inst += (
                "If asked what you can spend, first ask what is included or why it is relevant. "
                "If the caller already explained the offer, respond to that detail instead."
            )
        competitor_inst = "Do not volunteer competitor names or figures before understanding the offer."

    # 5. Active Objections & Authority Context
    active_objs = []
    for m in truth.unresolved_misconceptions[:2]:
        safe_m = "Unverified worry, never a fact: " + _safe_prompt_text(concern_cue(m), 160)
        if truth.objection_progress.get(m, 0) >= 1:
            safe_m += " (they started addressing this, so probe once more about where to see it in writing before dropping it)"
        active_objs.append(safe_m)
    decision_maker = _safe_prompt_text(authority.final_decision_maker, 80)
    if authority.approval_required and not authority.approval_addressed:
        active_objs.append(f"Need {decision_maker}'s agreement before finalizing any payment.")
    elif authority.uses_authority_as_fake_excuse and psych.trust_score < 65:
        active_objs.append(f"Use talking to {decision_maker} as a polite excuse if pressured to pay now.")

    if truth.convertibility == "unconvertible_bad_fit":
        # Tell speaker naturally using competitor name WITHOUT internal label or robotic phrasing
        settled_ref = comp_name or "another provider"
        active_objs.insert(
            0,
            f"You already signed up and paid with {settled_ref} recently and are happy with how it's going; "
            "be polite, clarify you aren't looking to switch right now, and do not agree to buy.",
        )

    # 6. Hard Decision & Hang-Up Gate Instruction
    effective_offer = current_rep_offer or price.lowest_rep_offered_price or price.product_selling_price
    if psych.deal_outcome == "disqualified_cleanly":
        closing_perm = (
            "The salesperson respectfully recognised this isn't the right fit right now. "
            "Thank them warmly for being honest and wrap up the call politely."
        )
    elif psych.should_hangup_gate:
        closing_perm = (
            "YOUR PATIENCE IS EXHAUSTED. Say one blunt, realistic closing line ending the call right now "
            "(e.g., 'Look, I'm not interested, please don't call again') and stop."
        )
    elif not psych.can_purchase_gate:
        flags = psych.conviction_flags
        reasons = []
        if not flags.need_discovered:
            reasons.append("they haven't genuinely understood your real situation or goal yet")
        if not flags.value_proven:
            reasons.append("you can't tell yet how this would help you")
        if effective_offer > price.current_reservation_price:
            reasons.append("it feels expensive for what you'd get")
        if truth.unresolved_misconceptions:
            reasons.append("you still have unanswered questions")
        if authority.approval_required and not authority.approval_addressed:
            reasons.append(f"you still need to consult {decision_maker}")
        if (
            truth.convertibility == "hard_convertible"
            or psych.archetype_key in ("burned_past_buyer", "hostile_cold_call", "committee_deferrer")
        ) and not flags.risk_addressed:
            reasons.append("you need to know what happens if it doesn't work out")
        reason_clause = "; ".join(reasons) if reasons else "you are not fully convinced yet"
        closing_perm = (
            f"STRICT SYSTEM RULE: You are FORBIDDEN from agreeing to buy, confirming enrollment/order, "
            f"or asking for a payment link on this turn because {reason_clause}. "
            "Stay true to your speaking style: you can hear them out without agreeing to buy. "
            "Allow brief small talk and steer back to the call when it drifts. Raise a doubt only if it matters right now."
        )
    else:
        closing_perm = (
            "You are genuinely convinced by the value and the price fits! "
            "If the salesperson asks to proceed or send the enrollment/payment details, agree naturally. "
            "Otherwise, give a clear positive buying signal (e.g., ask about onboarding or payment/EMI steps)."
        )

    safe_claims = [_safe_prompt_text(c, 130) for c in truth.claims_made_to_rep[-8:]]
    emotion_and_tone = f"{psych.current_emotion.replace('_', ' ')} ({_qualitative_patience_cue(psych.patience_score)})"
    if customer_interrupted_trainee:
        emotion_and_tone += (
            ". NOTE: The salesperson was going on too long, so YOU just jumped in to cut them off mid-sentence—"
            "interject naturally right now (e.g., 'Hold on, hold on—seedha point pe aaiye' / "
            "'Wait a second, let me stop you there—how much is this actually?')."
        )
    elif interrupted_this_turn:
        emotion_and_tone += (
            ". Your previous sentence was cut off. The caller may have heard only the first words. "
            "Introduce any essential facts again in context, without assuming the caller heard the rest."
        )
        if interruption_style == "polite":
            emotion_and_tone += (
                ". NOTE: The salesperson politely jumped in to clarify—stay completely calm and respond normally "
                "without sounding annoyed."
            )
        elif interruption_style == "neutral":
            emotion_and_tone += (
                ". NOTE: The salesperson chimed in quickly—acknowledge briefly and keep the conversation moving naturally."
            )
        else:
            emotion_and_tone += (
                ". NOTE: The salesperson abruptly talked over you mid-sentence—react naturally like a real caller "
                "who got cut off (e.g., 'Wait, let me finish' or visible irritation if patience is low)."
            )

    if psych.cognitive.system_mode == "system1_overloaded":
        emotion_and_tone += (
            ". Your attention is overloaded right now; dense feature dumps or long ROI lectures feel exhausting until they respect your time."
        )
    if psych.cognitive.advisor_posterior >= 0.68:
        emotion_and_tone += (
            ". The caller's candid honesty earned genuine credibility—treat them like a straight-talking advisor."
        )
    elif psych.cognitive.advisor_posterior <= 0.24:
        emotion_and_tone += (
            ". The caller's pushy or exaggerated claims feel manipulative—stay guarded and question their motives."
        )

    return SanitizedSpeakerPromptState(
        persona_summary=persona_summary,
        self_memory_summary=self_memory_summary,
        relationship_memory_summary=relationship_memory_summary,
        communication_rules=communication_rules,
        current_emotion_and_tone=emotion_and_tone,
        budget_instruction=budget_inst,
        competitor_claim_instruction=competitor_inst,
        active_objections_to_press=active_objs,
        prior_claims_you_must_not_contradict=safe_claims,
        shared_document_context=shared_document_context or "No documents shared on this call yet.",
        closing_permission=closing_perm,
        must_end_call_now=psych.should_hangup_gate,
    )
