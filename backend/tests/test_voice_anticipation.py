import pytest

from app.voice.anticipation import forecast
from app.voice.realtime import VoiceChannel


@pytest.mark.parametrize("partial,final,changed", [
    ("आप अभी किस क्लास में", "आप अभी किस class में हैं?", "आप अभी किस class में हैं और कब शुरू करेंगे?"),
    ("आपको सबसे मुश्किल क्या लगता", "आपको सबसे मुश्किल क्या लगता है?", "आपको सबसे आसान क्या लगता है?"),
    ("पढ़ाई में सबसे मुश्किल क्या लगता है", "पढ़ाई में सबसे मुश्किल क्या लगता है आपको?", "पढ़ाई में सबसे मुश्किल क्या लगता है उनको?"),
    ("नमस्ते मैं अनु", "नमस्ते मैं अनु बैंक से बोल रही हूँ। अभी दो मिनट बात कर सकते हैं?",
     "नमस्ते मैं अनु बैंक से बोल रही हूँ। अभी दो मिनट बात कर सकते हैं या बाद में?"),
    ("सी ए में आपको किस चीज़", "CA में आपको किस चीज में support चाहिए?", "MBA में आपको किस चीज में support चाहिए?"),
    ("monthly price is ₹1800", "monthly price is ₹1,800. Is that okay?",
     "annual price is ₹1,800. Is that okay?"),
    ("साल की फीस ₹32000 है", "साल की फीस ₹32000 है। क्या आपके लिए ये ठीक रहेगा?",
     "साल की फीस ₹32000 है। क्या आप अभी payment करेंगे?"),
    ("support सिर्फ वीकेंड्स", "support सिर्फ weekends पे होती है।", "support सिर्फ weekdays पे होती है।"),
    ("ओके कैन आई कॉल यू बैक टुमारो इवनिंग पाँच बज", "Okay, can I call you back tomorrow evening 5:00 बजे?", "Can I call you back tomorrow evening 6 बजे?"),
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


def test_drafts_keep_all_details_outside_a_known_verb_ending():
    draft = forecast("दोपहर में मैसेज करें तो दो घंटे में जवाब", final=False)
    assert draft and draft == forecast("दोपहर में message करें तो 2 घंटे में जवाब मिलता है।", final=True)
    for change in ("एक घंटे में जवाब मिलता है", "दो घंटे में जवाब नहीं मिलता है",
                   "दो घंटे में जवाब मिलता है लेकिन हर दिन नहीं"):
        assert draft != forecast("दोपहर में message करें तो " + change, final=True)


def test_short_lead_in_does_not_block_the_next_clause():
    from app.engines.conversation_engine import SentenceChunker

    chunker = SentenceChunker(clause_min_words=5)
    assert chunker.feed("Accha, ") == []
    assert chunker.feed("ye toh mujhe samajh aaya, par ab") == ["Accha, ye toh mujhe samajh aaya,"]
    assert chunker.flush() == "par ab"


@pytest.mark.asyncio
async def test_stalled_voice_cools_only_that_call_and_never_switches_mid_reply(monkeypatch):
    import asyncio
    from app.engines import llm_client

    monkeypatch.setattr(llm_client.settings, "gemini_api_key", "test")
    monkeypatch.setattr(llm_client.settings, "sarvam_api_key", "test")
    monkeypatch.setattr(llm_client, "_VOICE_FAILOVER_SECONDS", .01)
    router = llm_client.LLMRouter()
    calls = []

    async def slow(**kwargs):
        calls.append("gemini")
        if len(calls) == 1:
            await asyncio.sleep(1)
        yield "एक बात"
        raise TimeoutError

    async def quick(**kwargs):
        calls.append("sarvam")
        yield "दूसरी बात"

    monkeypatch.setattr(router, "_stream_gemini", slow)
    monkeypatch.setattr(router, "_stream_sarvam", quick)
    async def run(call):
        return [t async for t in router.generate_stream(
            "prompt", [], session_affinity=call, provider_order_override=["gemini", "sarvam"]
        )]

    assert await run("one") == [("दूसरी बात", "sarvam")]
    assert await run("one") == [("दूसरी बात", "sarvam")]
    assert await run("two") == [("एक बात", "gemini")]
    assert calls == ["gemini", "sarvam", "sarvam", "gemini"]


def test_finish_one_concrete_detail_without_clipping_terms():
    from app.engines.buyer_rhythm import yield_after_thought

    fact = "My daughter has been in class 12 since April."
    assert yield_after_thought(fact, "answer", focus="discovery")
    assert not yield_after_thought(fact, "answer")
    assert not yield_after_thought("I will pay only if we agree on ₹15000.", "answer", focus="restriction")
    assert not yield_after_thought("She is in class 12 and needs help,", "answer", focus="discovery")


@pytest.mark.asyncio
async def test_warm_synthesis_stall_releases_socket_before_standard_fallback(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app.voice import realtime

    class SilentSocket:
        close_code = None

        async def send(self, data):
            pass

        async def recv(self):
            await asyncio.sleep(5)

        async def close(self):
            self.close_code = 1000

    channel = VoiceChannel(None)
    channel.output = socket = SilentSocket()
    monkeypatch.setattr(realtime, "_WARM_FIRST_AUDIO_SECONDS", .02)
    voice = SimpleNamespace(voice_id="shubh", language_code="hi-IN")
    assert await asyncio.wait_for(channel.speak("first", "एक बात", voice, "calm"), .3) is None
    assert socket.close_code and channel.output is None and "first" in channel.disabled


def test_spoken_hindi_preserves_names_and_other_languages():
    from app.voice.sarvam_provider import spoken_text
    from app.voice.realtime import normalize_introduction

    assert spoken_text("Haan, boliye.", "hi-IN") == "हाँ, boliye."
    assert spoken_text("Haanji is the name.", "hi-IN") == "Haanji is the name."
    assert spoken_text("Haan, yes.", "en-IN") == "Haan, yes."
    assert spoken_text("Mr Haan, hello!", "hi-IN") == "Mr Haan, hello!"
    assert normalize_introduction("मैं रीमा Rank Goose से बोल रही हूँ", "RankBoost") == "मैं रीमा RankBoost से बोल रही हूँ"
    assert normalize_introduction("Rank Goose का offer", "RankBoost") == "Rank Goose का offer"
    assert normalize_introduction("मैं Rank Goose से हूँ", "Elsewhere") == "मैं Rank Goose से हूँ"


def test_endpoint_routing_is_limited_to_uncommitted_backup_speech():
    from types import SimpleNamespace
    from app.engines.speculator import voice_order

    psych = SimpleNamespace(language_style="hindi", can_purchase_gate=False, deal_outcome="in_progress")
    call = SimpleNamespace(provider_mode="gemini_sarvam_voice", psych=psych)
    assert voice_order(call)[:2] == ["gemini", "sarvam"]
    assert voice_order(call, at_endpoint=True)[:2] == ["sarvam", "gemini"]
    psych.can_purchase_gate = True
    assert voice_order(call, at_endpoint=True)[0] == "gemini"
    psych.can_purchase_gate = False
    psych.language_style = "tamil"
    assert voice_order(call, at_endpoint=True)[0] == "gemini"


def test_polite_confirmation_still_requires_exact_agreement():
    from datetime import datetime, timezone
    from app.engines.followup import agreement
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    offer = "Can I call you back tomorrow evening at 7?"
    assert agreement(offer, "Haan ji, kal shaam 7 baje theek rahega.", now)
    assert not agreement(offer, "Haan ji", now)
    assert not agreement(offer, "Haan ji, kal shaam 6 baje theek rahega.", now)
    assert not agreement(offer, "Haan ji, kal shaam 7 baje theek rahega agar main free hoon", now)


def test_spoken_callback_accepts_polite_restatements_but_not_a_change_of_mind():
    from datetime import datetime, timezone
    from app.engines.followup import agreement
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    offer = "Okay, can I call you back tomorrow evening 5:00 baje?"
    assert agreement(offer, "Haan, theek hai. Paanch baje call kariye.", now)
    assert agreement(offer, "Haan, paanch baje theek hai. Main tab free rahungi.", now)
    assert agreement(offer, "हाँ, उस समय बात कर सकते हैं।", now)
    assert agreement(offer, "Haaan, paanch baje theek hai. Tab tak main details dekh lungi.", now)
    for reply in (
        "हाँ, उस समय बात नहीं कर सकते हैं।",
        "Haaan, paanch baje theek hai. Tab tak main details dekh lungi agar free hoon.",
        "Haan, theek hai. Chhe baje call kariye.",
        "Haan, paanch baje theek hai. Main tab free nahi rahungi.",
        "Paanch baje call kariye agar main free hoon.",
        "शाम पाँच बजे ठीक रहेगा।पाँच बजे नहीं, छह बजे कीजिएगा।",
    ):
        assert not agreement(offer, reply, now)


@pytest.mark.parametrize("partial, ending, alternative", [
    ("तैयारी के वक्त सबसे मुश्किल क्या", " लगता है आपको?", " है और क्यों?"),
    ("Sorry, मैंने जल्दी की। पहले आपकी परेशानी", " सुनते हैं।", " खत्म करेंगे।"),
    ("बताइए आप किस क्लास", " में हैं?", " में जाना चाहते हैं?"),
])
def test_early_question_drafts_need_the_exact_predicate(partial, ending, alternative):
    draft = forecast(partial, final=False)
    assert draft and draft == forecast(partial + ending, final=True)
    assert draft != forecast(partial + alternative, final=True)
    assert draft != forecast(partial, final=True)
