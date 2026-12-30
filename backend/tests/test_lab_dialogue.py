"""Regressions from the PitchCraft v3 conversation review."""
import pytest

from app.engines.buyer_dialogue import replay


@pytest.mark.parametrize("question,reply,answered", [
    ("What is the fee?", "We started in 2019.", False),
    ("How much is it?", "It is ₹25,000. Would EMI help?", True),
    ("What is the fee?", "₹25,000?", False),
    ("What is the fee?", "Rs. 1999, would EMI help?", True),
    ("What is the fee?", "We have 25000 students.", False),
    ("What is the fee?", "25,000", True),
    ("What is the fee?", "2019", False),
    ("How much?", "Pachis hazaar.", True),
    ("Refund policy?", "You have seven days.", True),
    ("फीस कितनी है", "पच्चीस हजार रुपये।", True),
    ("फीस कितनी है?", "पच्चीस हज़ार। क्या आप तैयार हैं?", True),
    ("फीस कितनी है?", "रुपये में बताऊँ?", False),
    ("What time are classes?", "Saturday at 5 pm", True),
    ("Is there a warranty?", "It lasts 2 years.", True),
])
def test_reply_evidence(question, reply, answered):
    result = replay([{"role": "assistant", "content": question}], reply)
    assert result.topic
    assert result.answered is answered
