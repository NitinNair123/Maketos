"""Voice regressions for cold, warm, and returning buyers."""
import pytest

from app.api.live_webrtc import _build_live_buyer_system_instruction
from app.engines.conversation_engine import prepare_fast_speaking_turn
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.spoken_brief import STUDY_CONCERN, SUPPORT_CONCERN, enquiry_cue
from tests.test_cold_call_realism import _build_state

TITLE = FLAGSHIP_JEE_PLAYBOOK["name"]


@pytest.mark.parametrize("mode", ["gemini_sarvam_voice", "gemini_live_webrtc"])
@pytest.mark.parametrize("language", ["hindi", "hinglish"])
def test_speech_only_cues_leave_profile_and_progress_intact(language, mode):
    state = _build_state("warm_inbound")
    state.provider_mode = mode
    state.psych.language_style = language
    state.self_memory.specific_pain_point = STUDY_CONCERN
    concern = TITLE + SUPPORT_CONCERN
    state.truth.unresolved_misconceptions = [concern]
    state.truth.objection_progress[concern] = 1
    if mode == "gemini_live_webrtc":
        prompt = _build_live_buyer_system_instruction(state, [], "Hello?")
    else:
        _, _, prompt, _ = prepare_fast_speaking_turn(state, [], "क्या परेशानी होती है?", phone_focus="discovery")
        assert "RankBoost" not in prompt
    assert TITLE not in prompt and "JEE prep" in prompt
    assert "personal accountability" not in prompt and "outcome track record" not in prompt
    assert "Two hours" in prompt and "my child" in prompt
    assert "take my calls" in prompt and "probe once more" in prompt
    assert "₹25,000" in prompt and "FORBIDDEN" in prompt
    assert TITLE in state.identity.known_requirement
    assert state.self_memory.specific_pain_point == STUDY_CONCERN
    assert state.truth.unresolved_misconceptions == [concern]


@pytest.mark.parametrize("caller", ["बैच का नाम क्या था?", "Kaunsa course?", "Which plan was it?"])
def test_direct_identification_only_for_warm_lead(caller):
    for kind in ("warm_inbound", "cold_call"):
        state = _build_state(kind)
        state.provider_mode = "gemini_sarvam_voice"
        _, _, prompt, messages = prepare_fast_speaking_turn(state, [], caller)
        assert (TITLE in prompt) == (kind == "warm_inbound")
        assert messages[-1]["content"] == caller
        assert caller not in prompt


def test_follow_up_preserves_actual_evidence_and_claims():
    state = _build_state("warm_inbound")
    state.truth.claims_made_to_rep = ["I compared the annual plan with the quarterly one."]
    summary = "They promised to send the quote for " + TITLE
    brief = compile_disclosure_policy(state, relationship_memory=[{"summary_text": summary}])
    assert summary in brief.relationship_memory_summary
    assert state.truth.claims_made_to_rep[0] in brief.prior_claims_you_must_not_contradict
    assert TITLE not in brief.persona_summary


@pytest.mark.parametrize("title,topic", [
    ("FlowSync Ops CRM — Annual B2B Team Plan", "CRM"),
    ("ShieldPay Smart POS & Instant Settlement", "POS"),
    ("Homecare Plus — Annual service for two units", "Homecare Plus"),
])
def test_brief_works_across_products(title, topic):
    requirement = f"Inquired about {title} pricing and outcome track record."
    assert topic in enquiry_cue(requirement)
    assert title not in enquiry_cue(requirement)
    custom = "Asked about a ₹300 fee on " + title
    assert enquiry_cue(custom) == custom


@pytest.mark.parametrize("misconception", FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"]["common_misconceptions"])
def test_training_hypotheses_are_not_a_personal_history(misconception):
    state = _build_state("warm_inbound")
    state.truth.unresolved_misconceptions = [misconception]
    state.truth.objection_progress[misconception] = 1
    for mode in ("gemini_live_webrtc", "gemini_sarvam_voice"):
        state.provider_mode = mode
        cues = " ".join(compile_disclosure_policy(state).active_objections_to_press)
        assert "Unverified worry" in cues and "probe once more" in cues
        assert misconception not in cues and "3 weeks" not in cues
    assert state.truth.unresolved_misconceptions == [misconception]
