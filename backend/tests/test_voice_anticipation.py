import pytest

from app.voice.anticipation import forecast
from app.voice.realtime import VoiceChannel


@pytest.mark.parametrize("partial,final,changed", [
    ("नमस्ते मैं अनु", "नमस्ते मैं अनु बैंक से बोल रही हूँ। अभी दो मिनट बात कर सकते हैं?",
     "नमस्ते मैं अनु बैंक से बोल रही हूँ। अभी दो मिनट बात कर सकते हैं या बाद में?"),
    ("सी ए में आपको किस चीज़", "CA में आपको किस चीज में support चाहिए?", "MBA में आपको किस चीज में support चाहिए?"),
    ("monthly price is ₹1800", "monthly price is ₹1,800. Is that okay?",
     "annual price is ₹1,800. Is that okay?"),
    ("साल की फीस ₹32000 है", "साल की फीस ₹32000 है। क्या आपके लिए ये ठीक रहेगा?",
     "साल की फीस ₹32000 है। क्या आप अभी payment करेंगे?"),
    ("support सिर्फ वीकेंड्स", "support सिर्फ weekends पे होती है।", "support सिर्फ weekdays पे होती है।"),
    ("क्या मैं आपको कल सुबह आठ बजे", "क्या मैं आपको कल सुबह 8 बजे फोन करूँ?",
     "क्या मैं आपको कल सुबह 9 बजे फोन करूँ?"),
    ("can I call you back tomorrow morning at six", "Can I call you back tomorrow morning at 6?",
     "Can I call you back tomorrow morning at 6 or 8?"),
])
def test_verified_meaning(partial, final, changed):
    draft = forecast(partial, final=False)
    assert draft and draft == forecast(final, final=True)
    assert draft != forecast(changed, final=True)


@pytest.mark.parametrize("text", [
    "नमस्ते मैं राहुल", "अब हमें बात नहीं करनी", "क्या अभी बात कर सकते हैं लेकिन बस एक बात",
    "monthly price is ₹1,800. Is that okay if there's a fee?", "fees ₹500.50 is that okay?",
    "Can I call you back tomorrow morning?", "Can I call you back tomorrow morning at 8 after breakfast?",
    "क्या मैं आपको कल शाम 7 बजे फोन करूँ या नहीं?", "classes only on weekdays and not Mondays",
    "what kind of help do you need if you buy now?", "Cowork, pull the brochure",
])
def test_changes_cannot_release_predictions(text):
    assert forecast(text, final=True) is None


@pytest.mark.asyncio
async def test_draft_lifetime_is_a_single_speaker_turn():
    channel = VoiceChannel(None)
    channel.begin().set_result("annual price is ₹8500")
    channel.prediction = forecast(channel.final.result(), final=False)
    channel.begin(resume=True)
    assert channel.prediction
    channel.begin()
    assert channel.prediction is None
    await channel.close()
