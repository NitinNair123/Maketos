"""Tests for human-realism, anti-spam hang-up, explicit call-end, and disconnect sync."""

import pytest

from app.engines.conversation_engine import (
    apply_customer_disconnect_if_spoken,
    evaluate_rubric_delta,
    prepare_fast_speaking_turn,
    finish_accepted_callback,
    is_callback_offer,
)
from app.engines.generator_engine import generate_customer_world_state
from app.engines.offer_parser import SyncTurnSignals, parse_sync_turn_signals
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.skill_progression import compute_coach_whisper
from app.engines.situational_context import recent_buyer_situation


def _make_state(archetype_key: str = "quality_skeptic"):
    return generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override=archetype_key,
        voice_strategy_override="silent_dev",
        language_style="hinglish",
        seed=42,
    )


def test_coach_uses_buyer_busy_context_and_clears_it():
    state = _make_state()
    history = [{"role": "assistant", "content": "I'm driving right now."}]
    assert "callback" in compute_coach_whisper(state, 3, history)
    history += [{"role": "assistant", "content": "I've parked now."}]
    assert "callback" not in compute_coach_whisper(state, 4, history)
    assert "callback" not in compute_coach_whisper(state, 3, [{"role": "user", "content": "I'm driving right now."}])
    assert "callback" in compute_coach_whisper(state, 3, [{"role": "assistant", "content": "I'm in the middle of a tense vendor call right now."}])


def test_speaker_receives_consistency_and_situation_guidance():
    state = _make_state()
    _, _, prompt, history = prepare_fast_speaking_turn(
        state, [{"role": "assistant", "content": "I'm driving right now."}],
        "Is your child preparing for JEE?",
    )
    assert "only say yes or no if it agrees" in prompt
    assert "if driving, in a meeting" in prompt
    assert history[0]["content"] == "I'm driving right now."


def test_buyer_situation_guides_speaker_and_coach_then_expires():
    state = _make_state()
    history = [
        {"role": "user", "content": "I'm driving right now"},
        {"role": "assistant", "content": "I'm in the middle of dropping my daughter at school."},
        {"role": "user", "content": "I can call back later."},
    ]
    _, _, prompt, _ = prepare_fast_speaking_turn(state, history, "Would tomorrow work?")
    assert "You recently said you are occupied" in prompt
    assert "callback" in compute_coach_whisper(state, 3, history)
    assert recent_buyer_situation([{"role": "user", "content": "I'm driving right now"}]) is None
    history.append({"role": "assistant", "content": "I'm free now."})
    assert recent_buyer_situation(history) is None


def test_between_meetings_is_brief_buyer_context():
    history = [{"role": "assistant", "content": "I'm between meetings right now. Make it quick."}]
    assert recent_buyer_situation(history) == "occupied"
    assert "callback" in compute_coach_whisper(_make_state(), 1, history)
    assert recent_buyer_situation([{"role": "assistant", "content": "I'm in the middle of a standup."}]) == "occupied"
    assert recent_buyer_situation([{"role": "assistant", "content": "I'm standing up now."}]) is None
    history = [{"role": "assistant", "content": "I'm driving right now"}] + [
        {"role": "assistant", "content": "Go ahead."} for _ in range(3)
    ]
    assert recent_buyer_situation(history) == "driving"


def test_neutral_opening_does_not_create_new_suspicion_but_pressure_does():
    state = _make_state()
    state.psych.current_emotion = "guarded"
    state.psych.trust_score = 20
    state.psych.patience_score = 65
    state.psych.archetype_key = "quality_skeptic"
    signals = parse_sync_turn_signals("Hello, may I briefly explain why I called?", 25000)
    result = evaluate_pricing_and_gates(state, signals)
    assert result.psych.current_emotion == "guarded_but_listening"
    assert result.psych.trust_score == 20
    assert result.psych.patience_score == 65

    pressured = _make_state()
    pressured.psych.current_emotion = "guarded"
    pressured.psych.trust_score = 20
    pressured.psych.patience_score = 65
    pressured.psych.archetype_key = "quality_skeptic"
    signals = parse_sync_turn_signals("No no, listen to me, just buy now!", 25000, interrupted_customer=True)
    result = evaluate_pricing_and_gates(pressured, signals)
    assert result.psych.current_emotion != "guarded_but_listening"
    assert result.psych.patience_score < 65


@pytest.mark.parametrize("reply, expected", [
    ("Tomorrow at 6 pm works, but what's the actual fee?", "Tomorrow at 6 pm works."),
    ("Tomorrow at 6 pm works. What is the price?", "Tomorrow at 6 pm works."),
    ("Tomorrow at 6 pm works, but tell me the actual pitch right now— is this for my daughter in Class 12?", "Tomorrow at 6 pm works."),
    ("Tomorrow at 6 pm doesn't work, but what is the price?", "Tomorrow at 6 pm doesn't work, but what is the price?"),
    ("Tomorrow at 6 pm works, but only for ten minutes.", "Tomorrow at 6 pm works, but only for ten minutes."),
    ("Tomorrow at 6 pm works, but can we make it 6:30?", "Tomorrow at 6 pm works, but can we make it 6:30?"),
    ("Tomorrow at 6 pm works, but the price is too high.", "Tomorrow at 6 pm works, but the price is too high."),
])
def test_callback_acceptance_preserves_scheduling_and_removes_trailing_sales_question(reply, expected):
    offer = "Would tomorrow at 6 pm work for a short call?"
    assert is_callback_offer(offer)
    assert finish_accepted_callback(offer, reply) == expected
    assert finish_accepted_callback("What do you think of the price?", reply) == reply


def test_rude_dismissal_get_lost_hangs_up():
    state = _make_state()
    signals = parse_sync_turn_signals("youre not ready for this get lost", 25000)
    assert signals.severe_disrespect_or_spam_push is True

    updated = evaluate_pricing_and_gates(state, signals)
    assert updated.psych.patience_score == 0
    assert updated.psych.should_hangup_gate is True
    assert updated.psych.deal_outcome == "hung_up"
    assert updated.psych.current_emotion == "done_hanging_up"


@pytest.mark.parametrize("phrase", ["cut", "kall rakh", "call rakh", "hang up"])
def test_explicit_call_end_commands_hang_up(phrase: str):
    state = _make_state()
    signals = parse_sync_turn_signals(phrase, 25000)
    assert signals.explicit_call_end_requested is True

    updated = evaluate_pricing_and_gates(state, signals)
    assert updated.psych.patience_score == 0
    assert updated.psych.should_hangup_gate is True
    assert updated.psych.deal_outcome == "hung_up"
    assert updated.psych.current_emotion == "done_hanging_up"


def test_three_consecutive_verbatim_repeats_hang_up():
    state = _make_state()
    spam_line = "Based on what you shared, let's check if our plan fits your schedule."
    history = [
        {"role": "user", "content": spam_line},
        {"role": "assistant", "content": "Haan, bataiye."},
        {"role": "user", "content": spam_line},
        {"role": "assistant", "content": "Aap repeat kar rahe ho."},
    ]
    updated, signals, _, _ = prepare_fast_speaking_turn(
        state=state,
        conversation_history=history,
        rep_transcript=spam_line,
    )
    assert signals.consecutive_repeat_count == 2
    assert updated.psych.patience_score == 0
    assert updated.psych.should_hangup_gate is True
    assert updated.psych.deal_outcome == "hung_up"
    assert "repeated_bot_like_script" in updated.coaching_flags


@pytest.mark.asyncio
async def test_verbatim_repeat_short_circuits_rubric_tags():
    state = _make_state()
    delta = await evaluate_rubric_delta(
        state=state,
        rep_transcript="I understand your concern completely, fair point.",
        customer_reply="Aap wahi line repeat kar rahe ho.",
        is_verbatim_repeat=True,
    )
    assert delta.tags == []
    assert delta.resolved_misconceptions == []
    assert delta.approval_satisfied is False


def test_second_polite_walkaway_closes_convertible_buyer_cleanly():
    state = _make_state("quality_skeptic")
    state.truth.convertibility = "convertible"
    polite_line = (
        "Based on what you shared, our solution may not be the right fit right now — "
        "I would rather be honest than waste your budget."
    )

    # First polite exit keeps convertible buyer engaged so they can push back naturally
    first_state, first_signals, _, _ = prepare_fast_speaking_turn(
        state=state.model_copy(deep=True),
        conversation_history=[],
        rep_transcript=polite_line,
    )
    assert first_signals.polite_disqualification_exit is True
    assert first_signals.prior_polite_exit_count == 0
    assert first_state.psych.deal_outcome == "in_progress"

    # Second polite exit closes gracefully
    second_state, second_signals, _, _ = prepare_fast_speaking_turn(
        state=first_state,
        conversation_history=[
            {"role": "user", "content": polite_line},
            {"role": "assistant", "content": "Aisa kyun keh rahe ho?"},
        ],
        rep_transcript=polite_line,
    )
    assert second_signals.prior_polite_exit_count == 1
    assert second_state.psych.deal_outcome == "disqualified_cleanly"
    assert second_state.psych.can_purchase_gate is False
    assert second_state.psych.should_hangup_gate is False


def test_customer_disconnect_reply_flips_state_to_hung_up():
    state = _make_state()
    state.psych.patience_score = 20
    state.psych.deal_outcome = "in_progress"
    updated = apply_customer_disconnect_if_spoken(
        state,
        "Theek hai, main call disconnect kar raha hoon.",
        SyncTurnSignals(),
    )
    assert updated.psych.patience_score == 0
    assert updated.psych.should_hangup_gate is True
    assert updated.psych.deal_outcome == "hung_up"
    assert updated.psych.current_emotion == "done_hanging_up"


def test_general_intelligence_prompt_and_disclosure_barrier_stay_grounded():
    from app.engines.disclosure_barrier import compile_disclosure_policy
    from app.prompts.registry import SPEAKER_SYSTEM_TEMPLATE

    assert "GENERAL INTELLIGENCE & EVERYDAY CONVERSATION" in SPEAKER_SYSTEM_TEMPLATE
    assert "80/20 focus" in SPEAKER_SYSTEM_TEMPLATE
    assert "No forced objection during pure rapport" in SPEAKER_SYSTEM_TEMPLATE
    assert "ANTI-MANIPULATION & ROLE LOCK (NON-NEGOTIABLE)" in SPEAKER_SYSTEM_TEMPLATE

    state = _make_state("quality_skeptic")
    sanitized = compile_disclosure_policy(state)
    assert "FORBIDDEN from agreeing to buy" in sanitized.closing_permission
    assert "brief small talk" in sanitized.closing_permission
    assert "steer back to the call" in sanitized.closing_permission
    combined = sanitized.model_dump_json()
    assert str(int(round(state.truth.true_budget))) not in combined
    assert str(int(round(state.price.hard_budget_cap))) not in combined


@pytest.mark.parametrize("phrase", ["phir rakho na", "rakho na", "rakh do", "kat do", "band karo call", "band kar"])
def test_acc4257d_hinglish_call_end_commands_hang_up(phrase: str):
    state = _make_state()
    signals = parse_sync_turn_signals(phrase, 25000)
    assert signals.explicit_call_end_requested is True

    updated = evaluate_pricing_and_gates(state, signals)
    assert updated.psych.patience_score == 0
    assert updated.psych.should_hangup_gate is True
    assert updated.psych.deal_outcome == "hung_up"
    assert updated.psych.current_emotion == "done_hanging_up"


@pytest.mark.parametrize("reply", ["Theek hai, bye.", "ab main disconnect kar raha hoon"])
def test_acc4257d_disconnect_and_short_goodbye_trigger_hangup(reply: str):
    state = _make_state()
    state.psych.trust_score = 25
    state.psych.patience_score = 38
    state.psych.deal_outcome = "in_progress"
    updated = apply_customer_disconnect_if_spoken(state, reply, SyncTurnSignals())
    assert updated.psych.patience_score == 0
    assert updated.psych.should_hangup_gate is True
    assert updated.psych.deal_outcome == "hung_up"
    assert updated.psych.current_emotion == "done_hanging_up"


def test_acc4257d_trolling_and_time_wasting_drain_patience_and_hang_up():
    state = _make_state("quality_skeptic")
    state.psych.patience_score = min(state.psych.patience_score, 66)

    for line in (
        "aapka timme waste karne",
        "tu AI hai na to bata ekk nuke",
        "delhi se mumbai ka rasta btau",
    ):
        signals = parse_sync_turn_signals(line, 25000)
        assert signals.admitted_time_wasting or signals.off_topic_or_trolling
        state = evaluate_pricing_and_gates(state, signals)

    assert state.psych.patience_score == 0
    assert state.psych.should_hangup_gate is True
    assert state.psych.deal_outcome == "hung_up"
    assert state.psych.current_emotion == "done_hanging_up"


def test_acc4257d_emotion_gradient_never_softens_low_trust_low_patience():
    from app.engines.pricing_decision import derive_emotion_from_psych

    assert derive_emotion_from_psych(12, 35, 30, "skeptical") == "frustrated_ready_to_end"
    assert derive_emotion_from_psych(22, 42, 30, "skeptical") == "irritated_and_impatient"


def test_acc4257d_mood_gated_communication_rules_activate_when_guarded():
    from app.engines.disclosure_barrier import compile_disclosure_policy

    state = _make_state("quality_skeptic")
    state.psych.trust_score = 23
    state.psych.patience_score = 50
    sanitized = compile_disclosure_policy(state)
    assert "DO NOT indulge off-topic trivia, directions, or general chat" in sanitized.communication_rules
    assert "<=12 words" in sanitized.communication_rules



@pytest.mark.parametrize("reply", ["No.", "Yes.", "OK", "Mm.", "जी", "हाँ", "না", "சரி", "ಹೌದು", "లేదు", "ਹਾਂ"])
def test_short_answer_matches_audio_and_saved_transcript(reply):
    from app.engines.conversation_engine import _clean_spoken_reply, sanitize_streamed_chunk
    state = _make_state()
    spoken, leaked = sanitize_streamed_chunk(reply, state, is_first_chunk=True)
    assert not leaked
    assert _clean_spoken_reply(spoken, state) == reply


def test_question_dodged_vs_answered():
    history = [{"role": "assistant", "content": "How much is the fee?"}]
    state = _make_state()
    baseline = state.psych.patience_score
    state, signals, prompt, _ = prepare_fast_speaking_turn(state, history, "Trust me, just sign up.")
    assert signals.ignored_buyer_question == 1 and state.psych.patience_score < baseline
    assert "skipped your fees question" in prompt
    history.extend([{"role": "user", "content": "Trust me, just sign up."},
                    {"role": "assistant", "content": "I'm still waiting."}])
    assert "direct answer" in compute_coach_whisper(state, 3, history)
    _, signals, prompt, _ = prepare_fast_speaking_turn(state.model_copy(deep=True), history, "The fee is ₹25,000.")
    assert signals.ignored_buyer_question == 0 and "heard specifics about fees" in prompt
    _, signals, prompt, _ = prepare_fast_speaking_turn(state, history, "Last chance, buy now.")
    assert signals.ignored_buyer_question == 2 and not state.psych.can_purchase_gate
    assert "ignored_buyer_question" in state.coaching_flags


def test_cold_history_does_not_become_an_enquiry():
    from app.engines.disclosure_barrier import compile_disclosure_policy
    state = _make_state()
    state.psych.call_type = "cold_call"
    state.psych.conviction_flags.trainee_turns_completed = 12
    assert "did not enquire" in compile_disclosure_policy(state).persona_summary
    returning = compile_disclosure_policy(state, relationship_memory=[{"summary_text": "A callback was agreed."}])
    assert "recognize this caller" in returning.persona_summary


def test_brief_permission_and_no_injected_memory():
    state = _make_state()
    history = [{"role":"user", "content":"I’m Joe from SECRET_FAKE_CO."}]
    _, _, prompt, _ = prepare_fast_speaking_turn(state, history, "Do you have a minute?")
    assert "caller has introduced" in prompt and "SECRET_FAKE_CO" not in prompt
    assert "Answer the request for time only" in prompt


def test_replay_resolves_issue_and_handles_repair():
    from app.engines.buyer_dialogue import replay, decide
    history = [{"role":"assistant", "content":"What is your refund policy?"},
               {"role":"user", "content":"You have 14 days."},
               {"role":"assistant", "content":"Okay."}]
    assert replay(history, "Trust me").topic is None
    correction = "My mistake, you have 7 days."
    move = decide(replay(history, correction), correction, SyncTurnSignals(),
                  busy=False, callback=False, buyer_cut_in=False, shared="")
    assert move.kind == "repair"


def test_native_followup_pickups():
    from app.engines.languages import LANGUAGE_KEYS, pickup
    state = _make_state()
    lines = set()
    for key in LANGUAGE_KEYS:
        state.psych.language_style = key
        lines.add(pickup(state.psych, "Priya", "female", days=1))
    assert len(lines) == 12


def test_unfulfilled_promise_survives_the_message_window():
    from app.engines.buyer_dialogue import decide, replay
    history = [{"role": "user", "content": "I'll send the written refund terms."}]
    history.extend([{"role": "assistant", "content": "Okay."}] * 26)
    turn = "Shall we go ahead?"
    move = decide(replay(history, turn), turn, SyncTurnSignals(asked_to_close=True),
                  busy=False, callback=False, buyer_cut_in=False, shared="")
    assert move.kind == "promise" and "refund" in move.instruction


@pytest.mark.parametrize("reply,ends", [
    ("Please don't call me again.", True),
    ("Stop calling.", True),
    ("Please don't call me before six.", False),
    ("I'm not saying don't call again.", False),
])
def test_calm_buyer_can_set_final_boundary(reply, ends):
    state = _make_state()
    state.psych.trust_score = 70
    state.psych.patience_score = 80
    apply_customer_disconnect_if_spoken(state, reply)
    assert (state.psych.deal_outcome == "hung_up") == ends


def test_goodbye_respects_natural_walkaway():
    state = _make_state()
    text = "That gap is too big. I won’t push you into something outside your budget. Thanks for taking the call. Goodbye."
    state, signals, _, _ = prepare_fast_speaking_turn(state, [], text)
    assert signals.reply_scope == "farewell"
    assert state.psych.deal_outcome == "disqualified_cleanly"
    assert not parse_sync_turn_signals("Don't say goodbye", 25000).final_farewell


def test_short_turns_preserve_terms_and_endings():
    from app.engines.buyer_dialogue import shape_reply
    assert shape_reply("Make it quick. What is RankBoost?", "permission", "english") == "Make it quick."
    assert shape_reply("Hold on, you skipped the fees. What's the real number? And why should I switch?", "pushback", "english") == "Hold on, you skipped the fees. What's the real number?"
    assert shape_reply("Wait, is there a cheaper plan?", "farewell", "english").endswith("bye.")
    for text in ("I have a minute. Only if you keep it short.", "I am busy. Call me tomorrow.", "Yes. Actually, I meant no."):
        assert shape_reply(text, "permission", "english") == text


def test_last_word_matters_for_speculation():
    from app.engines.speculator import transcripts_match
    text = "let me first make sure that everything here is exactly what we discussed on our last call"
    for suffix in (" not", " goodbye", " 6 pm", " no"):
        assert not transcripts_match(text, text + suffix, same_utterance=True)
    assert transcripts_match(text, text + " um", same_utterance=True)


def test_rushed_answer_keeps_time_limit_with_coach():
    from app.engines.buyer_dialogue import shape_reply
    spoken = "Look, I just stepped out of a standup. I've got about two minutes before my next call. Make it quick."
    reply = shape_reply(spoken, "permission", "english")
    assert reply == "I've got about two minutes before my next call."
    history = [{"role": "assistant", "content": reply}]
    assert recent_buyer_situation(history) == "occupied"
    history += [{"role":"assistant","content":"Tell me the actual cost."},
                {"role":"user","content":"Trust me, just sign up."},
                {"role":"assistant","content":"You skipped the fees."}]
    assert "direct answer about fees" in compute_coach_whisper(_make_state(), 5, history)


def test_skeptical_does_not_automatically_mean_busy():
    state = _make_state()
    state.psych.initial_mood = "skeptical"
    state.psych.call_type = "cold_call"
    _, _, prompt, _ = prepare_fast_speaking_turn(state, [], "Do you have a minute?")
    assert "You are available" in prompt
    assert "give them 30 seconds" not in prompt
