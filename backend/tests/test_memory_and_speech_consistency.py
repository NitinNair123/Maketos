"""Regression tests for live memory extraction, expanded history window, and speech consistency."""

from unittest.mock import AsyncMock, patch

import pytest

from app.config import settings
from app.engines.conversation_engine import (
    _extract_deterministic_memory_facts,
    evaluate_rubric_delta,
    prepare_fast_speaking_turn,
)
from app.engines.generator_engine import generate_customer_world_state
from app.voice.sarvam_provider import _EMOTION_PROSODY_MAP, emotion_to_expressive_tags


def _sample_state():
    return generate_customer_world_state(
        product_name="PulseOps Logistics Cloud",
        selling_price=75000.0,
        verified_facts={"competitors": [{"name": "Tally Prime", "typical_price": 30000}]},
        difficulty="medium",
        language_style="hinglish",
        archetype_override="burned_past_buyer",
        product_category="B2B SaaS",
        product_description="Fleet & inquiry automation",
    )


def test_deterministic_memory_extraction_captures_claims_and_self_facts():
    state = _sample_state()

    turn4 = (
        "Honestly, sabse bada issue manual follow-ups ka hai... "
        "600 se zyada monthly inquiries spreadsheets aur WhatsApp pe hain."
    )
    claim4, self_fact4 = _extract_deterministic_memory_facts(turn4, state)
    assert self_fact4 is not None
    assert "monthly inquiries" in self_fact4.lower() or "spreadsheets" in self_fact4.lower()

    turn8 = (
        "₹45,000 abhi bhi zyada lag raha hai... Tally Prime ka option ₹30,000 ke aas-paas hai, "
        "aur mujhe co-founder se baat karni padegi."
    )
    claim8, _ = _extract_deterministic_memory_facts(turn8, state)
    assert claim8 is not None
    assert "45,000" in claim8 or "tally" in claim8.lower() or "co-founder" in claim8.lower()


@pytest.mark.asyncio
async def test_evaluate_rubric_delta_populates_memory_even_on_prism_path():
    state = _sample_state()
    mock_prism = {
        "tags": ["asked_relevant_discovery_question"],
        "resolved_misconceptions": [],
        "approval_satisfied": False,
        "prism_scores": {"asked_relevant_discovery_question": 0.91},
    }
    with (
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch(
            "app.engines.conversation_engine.evaluate_turn_with_prism",
            new=AsyncMock(return_value=mock_prism),
        ),
    ):
        delta = await evaluate_rubric_delta(
            state=state,
            rep_transcript="What is your biggest workflow headache right now?",
            customer_reply=(
                "600 monthly inquiries spreadsheets pe hain. "
                "Tally Prime ₹30,000 ka hai aur co-founder se baat karni padegi."
            ),
        )
    assert delta.provider == "sarvam_prism"
    assert delta.new_self_fact is not None
    assert delta.new_customer_claim is not None


def test_prepare_fast_speaking_turn_keeps_last_24_messages():
    state = _sample_state()
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"msg {i}"} for i in range(30)]
    _, _, _, recent = prepare_fast_speaking_turn(
        state=state,
        conversation_history=history,
        rep_transcript="latest line",
    )
    # 24 prior messages + 1 current rep transcript
    assert len(recent) == 25
    assert recent[0]["content"] == "msg 6"
    assert recent[-1]["content"] == "latest line"


def test_expressive_tags_suppress_angry_on_calm_openers():
    assert emotion_to_expressive_tags("frustrated_ready_to_end", text="Sorry, main busy hoon.") == ""
    assert emotion_to_expressive_tags("irritated_and_impatient", text="Hmm, written terms kya hain?") == ""
    assert emotion_to_expressive_tags("frustrated_ready_to_end", text="Bas karo, call rakh raha hoon!") == "<angry>"


def test_emotion_prosody_map_pitch_is_smoothly_bounded():
    assert all(abs(p["pitch"]) <= 0.03 for p in _EMOTION_PROSODY_MAP.values())
    assert all(0.95 <= p["loudness"] <= 1.10 for p in _EMOTION_PROSODY_MAP.values())
    assert all(1.00 <= p["pace"] <= 1.12 for p in _EMOTION_PROSODY_MAP.values())
