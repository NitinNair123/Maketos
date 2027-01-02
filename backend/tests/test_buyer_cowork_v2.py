from datetime import datetime, timezone

import pytest

from app.engines.cowork_vault import match_vault_docs, command_kind
from app.engines.followup import parse_slot, agreement, needs_slot_check
from app.engines.situational_context import recent_buyer_situation


NOW = datetime(2026, 12, 31, 21, tzinfo=timezone.utc)


@pytest.mark.parametrize("phrase", [
    "don't share pricing", "do not send pricing", "schedule a demo tomorrow at six",
    "share the unicorn manual", "send pricing or results", "share ShieldPay pricing",
    "share pricing and warranty", "send the comparison", "pricing मत भेजो",
])
def test_no_unrelated_documents(phrase):
    assert not match_vault_docs(phrase, "RankBoost Live", 3)


@pytest.mark.parametrize("phrase", [
    "share pricing", "pricing bhejo", "कीमत भेजो", "விலை அனுப்பு", "ధర పంపండి",
    "വില അയക്കൂ", "দাম পাঠাও", "કિંમત મોકલો", "ಬೆಲೆ ಕಳುಹಿಸಿ", "किंमत पाठवा", "ਕੀਮਤ ਭੇਜੋ", "ଦାମ ପଠାନ୍ତୁ",
])
def test_pricing_intent(phrase):
    assert command_kind(phrase) == "share"
    assert "pricing" in match_vault_docs(phrase, "RankBoost Live")[0]["filename"]


def test_multiple_topics():
    assert len(match_vault_docs("send pricing and comparison", "FlowSync", 3)) == 2


@pytest.mark.parametrize("phrase", ["I'm not in a meeting", "I'm on a call with you", "I'm not busy now"])
def test_not_occupied(phrase):
    assert recent_buyer_situation([{"role": "assistant", "content": phrase}]) is None


@pytest.mark.parametrize("reply", [
    "That works if my boss agrees.", "Tomorrow at 7 pm works.", "No, thanks.",
    "It works for my colleague.", "Okay?", "Yes, but only after seven.",
])
def test_no_false_closure(reply):
    assert agreement("Call tomorrow at 6 pm?", reply, NOW) is None


def test_ist_rollover_and_duration():
    result = agreement("Call tomorrow at 6 pm for 15 minutes?", "Yeah, six is fine.", NOW)
    explicit = agreement("Call tomorrow at 6 pm for 15 minutes?", "Tomorrow at 6 pm works.", NOW)
    assert explicit == {"status": "accepted", "start": "2027-01-02T18:00:00+05:30", "minutes": 15}
    assert result == explicit


@pytest.mark.parametrize("phrase", ["tomorrow", "tomorrow at 6", "today at 5 pm PST", "tomorrow at 5 or 6 pm"])
def test_ambiguous_time(phrase):
    with pytest.raises(ValueError):
        parse_slot(phrase, NOW)


@pytest.mark.parametrize("offer,answer", [
    ("कल शाम 6 बजे फोन करूँ?", "ठीक है"),
    ("நாளை மாலை 6 மணிக்கு அழைக்கவா?", "சரி"),
    ("kal shaam 6 baje call karu?", "theek hai"),
])
def test_native_callback(offer, answer):
    assert agreement(offer, answer, NOW)["start"] == "2027-01-02T18:00:00+05:30"


def test_buyer_context_uses_only_buyer_requests():
    from types import SimpleNamespace
    from app.engines.situational_context import buyer_context, conversation_guidance
    flags = SimpleNamespace(trainee_turns_completed=3, need_discovered=True,
                            value_proven=True, objections_resolved=False)
    history = [{"role": "assistant", "content": "Could you send the refund policy?"},
               {"role": "user", "content": "Please send pricing"}]
    ctx = buyer_context(history, flags)
    assert ctx.stage == "objections" and ctx.requested_topic == "refund"
    assert "shared evidence" in conversation_guidance(ctx, "refund.pdf")
    history.append({"role": "assistant", "content": "Got it, thanks."})
    assert buyer_context(history, flags).requested_topic is None


def test_confirmed_time_with_followup_agenda():
    offer = "Would a short call tomorrow at 6 pm work for you?"
    reply = "Fine, 6 pm works... but I'll need the written refund terms on that call, not just verbal promises."
    assert agreement(offer, reply, NOW)["agenda"] == "refund terms"
    assert not agreement(offer, "Fine, 6 pm works only if you send the refund terms first.", NOW)
    assert not agreement(offer, "Fine, 7 pm works but bring the brochure on that call.", NOW)


@pytest.mark.parametrize("offer,answer", [
    ("अच्छा, तो क्या मैं आपको कल शाम 5:00 बजे फिर फ़ोन करूं?", "हाँ, ठीक है। उस समय मैं फ्री रहूँगा, बात करते हैं।"),
    ("क्या मैं आपको कल शाम पाँच बजे फिर फोन करूँ?", "हाँ, ठीक है। कल शाम पाँच बजे कर लीजिये।"),
    ("Okay, can I call you back tomorrow evening 5:00 baje?", "Haan, theek hai. Kal paanch baje call kar lijiye."),
    ("Kal shaam paanch baje call karun?", "Haan, theek hai."),
    ("कल शाम ५ बजे फिर फ़ोन करूँ?", "हाँ, कल शाम ५ बजे बात करते हैं।"),
])
def test_spoken_callback(offer, answer):
    from app.engines.conversation_engine import is_callback_offer
    assert is_callback_offer(offer, "hindi")
    assert agreement(offer, answer, NOW)["start"].endswith("T17:00:00+05:30")


@pytest.mark.parametrize("answer", [
    "हाँ", "हाँ, लेकिन पहले फीस बताइए।", "हाँ, कल शाम छह बजे बात करते हैं।",
    "Haan theek hai, kal subah paanch baje call kar lena", "ठीक है?", "नहीं, कल मत करना",
    "ठीक है। कल शाम 5:30 बजे बात करते हैं।", "आज शाम पाँच बजे कर लीजिये।",
])
def test_uncertain_or_changed_spoken_time(answer):
    assert agreement("कल शाम पाँच बजे कॉल करूँ?", answer, NOW) is None


@pytest.mark.parametrize("reply,expected", [
    ("कल शाम को पांच बजे कर लीजिए। मैं समझ लूँगा पूरी डिटेल।", True),
    ("हाँ, कल शाम पाँच बजे ठीक रहेगा। उसी समय बात करते हैं।", True),
    ("कल शाम को सात बजे कर लीजिए। मैं समझ लूँगा पूरी डिटेल।", False),
    ("ठीक है। कल शाम को पाँच बजे कॉल करिए। पहले अपना कोर्स भेजिए।", False),
    ("हाँ, कल 5 बजे ठीक रहेगा। अगर मेरे बॉस ने छुट्टी दे दी।", False),
    ("हाँ, कल शाम पाँच बजे ठीक रहेगा। या फिर छह बजे।", False),
    ("आज शाम पाँच बजे कॉल कर दीजिये। तब बात करेंगे।", False),
])
def test_callback_restatement_with_discussion(reply,expected):
    result = agreement("कल शाम 5:00 बजे फिर फ़ोन करूं?", reply, NOW)
    assert bool(result) == expected


def test_mixed_script_punctuation_and_counteroffer():
    proposal = "Okay, can I call you back tomorrow evening? 5 बजे?"
    assert agreement(proposal, "Haan, theek hai. Kal shaam ko paanch baje call kar lijiye.", NOW)
    assert agreement(proposal, "Haan, paanch baje theek rahega. Tab tak main baaki options bhi dekh leta hoon.", NOW)
    assert not agreement(proposal, "Kal 5 baje toh main busy rahungi. 7 baje ke baad call karna.", NOW)
    assert not agreement(proposal, "Haan, theek hai. Tab tak pehle fees bhej dena.", NOW)


@pytest.mark.parametrize("tail,expected", [
    ("तब तक मैं बाकी चीज़ें भी देख लूँगा।", True),
    ("तब तक मैं ये भी देख लूँगा कि बच्चा खुद कितना serious है।", True),
    ("तब तक मैं ये भी देख लूँगा कि बच्चा खुद कितना serious है। फिर कॉल का समय तय करेंगे।", False),
    ("तब तक मैं सोच लूँगी कि ये ऑनलाइन क्लास काम कैसे करेगी।", True),
    ("उस वक्त मैं घर पर रहूँगा तो आराम से बात कर पाएंगे।", True),
    ("उस वक्त मैं घर पर रहूँगा तो आराम से बात कर पाएंगे। और फीस का जवाब तैयार रखिएगा।", True),
    ("Tab tak main father se bhi discuss kar loon.", True),
    ("Tab tak main father se bhi discuss kar loon. Otherwise call at 7.", False),
    ("तब तक मैं सोच लूँगी कि फोन उठाना है या नहीं।", False),
    ("उस वक्त मैं घर पर रहूँगा तो बात कर पाएंगे। पहले फीस बता दीजिए।", False),
    ("तब तक मैं बाकी चीज़ें भी देख लूँगा। कल शाम सात बजे करिए।", False),
])
def test_callback_plans_after_a_matching_time(tail, expected):
    proposal = "कल शाम पाँच बजे फ़ोन करूँ?"
    assert bool(agreement(proposal, "कल शाम पाँच बजे ठीक रहेगा। " + tail, NOW)) == expected
    assert not agreement(proposal, "कल शाम चार बजे ठीक रहेगा। " + tail, NOW)


@pytest.mark.parametrize("verb", [
    "कॉल कर लीजिएगा", "कर लीजियेगा", "फोन कर दीजिएगा", "करियेगा",
    "call kar dijiyega", "call kar lijiega", "kar lijiyega",
])
def test_polite_callback_imperative(verb):
    proposal = "कल शाम पाँच बजे फ़ोन करूँ?"
    assert agreement(proposal, f"हाँ, ठीक है, 5 बजे {verb}।", NOW)
    assert not agreement(proposal, f"हाँ, ठीक है, 6 बजे {verb}।", NOW)
    assert not agreement(proposal, f"हाँ, ठीक है, 5 बजे {verb} अगर मैं फ्री हूँ।", NOW)


@pytest.mark.parametrize("reply,accepted", [
    ("Haan, theek hai... paanch baje chalega.", True),
    ("Haan, tab theek hai. Main free rahungi.", True),
    ("हाँ, तब ठीक रहेगा।", True),
    ("कल शाम पाँच बजे का समय ठीक रहेगा।", True),
    ("Kal paanch baje ka slot theek hai.", True),
    ("कल शाम सात बजे का समय ठीक रहेगा।", False),
    ("कल शाम पाँच बजे का समय ठीक रहेगा?", False),
    ("Haan, tab", False),
    ("Haan, tab theek hai agar main free rahungi.", False),
    ("Haan, tab nahi. Chhe baje theek hai.", False),
    ("ठीक है, कल शाम 5:00 बजे बात कर सकते हैं।", True),
    ("ठीक है, कल शाम 5:00 बजे बात कर सकते हैं?", False),
    ("कल शाम 5:00 बजे बात कर सकते हैं अगर समय मिला।", False),
    ("Kal shaam 5 baje baat kar sakte hain.", True),
    ("Haan, 5:00 baje theek rahega. Aap call kar lijiyega.", True),
    ("Haan, 5:00 baje theek rahega. Aap call mat karna.", False),
    ("Haan, 5 baje theek hai, tab main ghar par free rahunga.", True),
    ("Haan, 5 baje call kar lijiye, main free rahoonga.", True),
    ("Haan, 5 baje call kar lijiye, main free nahi rahoongi.", False),
    ("Kal 5 baje chalega, us time main available rahungi.", True),
    ("कल शाम 5 बजे ठीक रहेगा, तब मैं घर पर खाली रहूँगी।", True),
    ("Haan, 5 baje theek hai, tab main ghar par free nahi rahunga.", False),
    ("Haan, 5 baje chalega agar ghar par free rahunga.", False),
    ("Haan, paanch baje chalega?", False),
    ("Haan, 6 baje chalega, tab main ghar pe free rahunga.", False),
])
def test_callback_availability_requires_a_definite_answer(reply, accepted):
    assert bool(agreement("kal shaam 5 baje call karoon?", reply, NOW)) == accepted


@pytest.mark.parametrize("reply,accepted", [
    ("Haan, kal shaam paanch baje call kar sakte hain.", True),
    ("Haan ji, aap kal shaam paanch baje call kar sakte hain.", True),
    ("Haan, kal shaam paanch baje call kijiye.", True),
    ("हाँ, कल शाम पाँच बजे कॉल कर सकते हैं।", True),
    ("Haan, kal shaam paanch baje call kar sakte hain?", False),
    ("Haan, kal shaam chhe baje call kar sakte hain.", False),
    ("Kal shaam paanch baje call kar sakte hain agar free raha.", False),
    ("Kal shaam paanch baje payment kar sakte hain.", False),
    ("Haan, subidha rahegi, tab baat karte hain.", True),
    ("Haan, suvidha rahegi. Tab baat kar lenge.", True),
    ("हाँ, सुविधा रहेगी। तब बात करते हैं।", True),
    ("Haan, kal paanch baje baat karenge.", True),
    ("Haan, theek hai. Kal paanch baje mock analysis rehta hai.", False),
    ("Haan, suvidha rahegi.", False),
    ("Baat karenge.", False),
    ("Haan, subidha rahegi, tab baat karte hain agar free hoon.", False),
    ("Haan, kal chhe baje baat karenge.", False),
    ("Haan, suvidha rahegi, tab baat karte hain?", False),
    ("Haan, kal subah paanch baje baat karenge.", False),
])
def test_spoken_hinglish_callback_keeps_conditions_and_conflicts(reply, accepted):
    offer = "Okay, can I call you back tomorrow evening 5:00 baje?"
    result = agreement(offer, reply, NOW)
    assert bool(result) is accepted
    if accepted:
        assert result["start"].endswith("T17:00:00+05:30")


@pytest.mark.parametrize("reply,ok", [
    ("कल रविवार शाम को पाँच बजे कर लीजिये।", True),
    ("हाँ, कल रविवार, शाम पाँच बजे कॉल कर सकते हैं।", True),
    ("Kal Sunday shaam paanch baje call kar lijiye.", True),
    ("Kal ravivaar shaam 5 baje theek hai.", True),
    ("कल सोमवार शाम पाँच बजे कर लीजिये।", False),
    ("कल रविवार शाम छह बजे कर लीजिये।", False),
    ("कल रविवार सुबह पाँच बजे कर लीजिये।", False),
    ("कल रविवार शाम पाँच बजे कर लीजिये अगर मैं फ्री हूँ।", False),
    ("कल रविवार शाम को पाँच बजे कर लीजिये?", False),
    ("कल रविवार सोमवार शाम को पाँच बजे कर लीजिये।", False),
    ("रविवार शाम पाँच बजे कर लीजिये।", False),
])
def test_weekday_restatement_only_matches_the_offered_ist_day_and_hour(reply, ok):
    # Friday UTC, already Saturday in India. Tomorrow in India is Sunday.
    now = datetime(2027, 1, 1, 20, tzinfo=timezone.utc)
    offer = "अच्छा, तो क्या मैं आपको कल शाम 5:00 बजे फिर फ़ोन करूं?"
    saved = agreement(offer, reply, now)
    assert bool(saved) is ok
    if ok:
        assert saved["start"] == "2027-01-03T17:00:00+05:30"


def test_contradictory_weekday_needs_clarification_instead_of_booking():
    now = datetime(2027, 1, 2, 8, tzinfo=timezone.utc)
    assert needs_slot_check("kal shaam 5 baje call karoon?", "कल सोमवार शाम पांच बजे कर लीजिये।", now)
    assert not agreement("कल सोमवार शाम पाँच बजे फ़ोन करूं?", "हाँ", now)


@pytest.mark.parametrize("reply,ok", [
    ("Haan, paanch bje call kar lijiye.", True),
    ("Kal shaam 5bje call kijiye.", True),
    ("Haan, 5 bajey theek hai.", True),
    ("Haan, 6 bje call kar lijiye.", False),
    ("Haan, 5 bje ya 6 bje call kar lijiye.", False),
    ("Haan, subah paanch bje call kar lijiye.", False),
    ("Paanch bje call kar sakte hain?", False),
    ("Haan, paanch bje call kar lijiye agar time mila.", False),
    ("Haan, paanch bje mock analysis rehta hai.", False),
])
def test_transcribed_hour_suffix_still_requires_matching_appointment(reply, ok):
    offer = "Okay, can I call you back tomorrow evening 5:00 baje?"
    assert bool(agreement(offer, reply, NOW)) is ok
    assert not agreement("Kal 5 bje call karoon?", reply, NOW)
