import numpy as np
from app.engines.acoustics import acoustic_profile
from app.engines.steadiness import continuity
from app.engines.delivery import measure
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.offer_parser import SyncTurnSignals
from tests.test_cold_call_realism import _build_state
from tests.test_acoustics import signal


def test_dont_lose_pauses_at_interval_boundaries():
    pcm = signal()
    mask = np.ones(len(pcm)//2, bool)
    for second in (8, 16):
        mask[second*16000-8000:second*16000+8000] = False
    summary = {}
    parts = acoustic_profile(pcm, mask, (), summary)
    assert sum(p["pauses_over_300ms"] for p in parts) == 2
    assert sum(p["pause_seconds"] for p in parts) == 2
    assert summary["highlights"][0]["seconds"] == 1
    joined = {}
    acoustic_profile(pcm, mask, (128000, 256000), joined)
    assert not joined["highlights"]
    assert joined["confidence"] > summary["confidence"]


def test_short_sample_has_limited_support_and_clipping_is_rejected(monkeypatch):
    points = np.arange(250)
    result = continuity(points, np.zeros(250), np.ones(250))
    assert result["coverage"] == "limited" and result["confidence"] < 75
    monkeypatch.setattr("app.engines.delivery.speech_mask",
                        lambda p, j: np.ones(len(p)//2, bool))
    summary = {}
    assert not measure(np.full(80000, 32767, "<i2").tobytes(), [], summary)[0]
    assert summary["quality"] == "clipping"


def test_refresh_cannot_double_warm_or_erase_friction():
    state = _build_state()
    p = state.psych
    p.patience_score = 90
    p.trust_score = p.perceived_value_score = 85
    p.current_emotion = "guarded_but_listening"
    evaluate_pricing_and_gates(state, SyncTurnSignals(buyer_move="evaluate"))
    assert p.current_emotion == "curious_and_warming_up"
    evaluate_pricing_and_gates(state, SyncTurnSignals(), refresh=True)
    assert p.current_emotion == "curious_and_warming_up"
    for misses in (1, 2):
        evaluate_pricing_and_gates(state, SyncTurnSignals(ignored_buyer_question=misses))
    assert p.current_emotion == "mildly_annoyed"
    evaluate_pricing_and_gates(state, SyncTurnSignals(), refresh=True)
    assert p.current_emotion == "mildly_annoyed"
    evaluate_pricing_and_gates(state, SyncTurnSignals(buyer_move="absorb"))
    assert p.current_emotion == "guarded_but_listening"
    assert p.conversational_friction == 1
    evaluate_pricing_and_gates(state, SyncTurnSignals(buyer_move="evaluate"))
    assert p.conversational_friction == 0 and p.current_emotion == "curious_and_warming_up"


def test_recheck_copied_tone_only_with_disagreeing_evidence():
    from app.engines.delivery import HybridAssessment, needs_second_listen
    part = dict(fillers=0, repetitions=0, restarts=0, modulation=50, tone="flat",
                tone_cue="steady even pace", tip="Try stress")
    result = HybridAssessment(assessable=True, evidence="steady", exercise="vary",
                              modulation=50, sections=[part, part])
    low = {"pitch_span_semitones": 0.7}
    high = {"pitch_span_semitones": 6}
    assert not needs_second_listen([low, low], result)
    assert needs_second_listen([low, high], result)
    result.sections[1].tone_cue = "rising pitch before the close"
    assert not needs_second_listen([low, high], result)

    result.sections.append(result.sections[0])
    assert needs_second_listen([low, high, low], result)


def test_payment_pressure_and_repair_have_different_emotional_effects():
    from app.engines.buyer_dialogue import replay
    state = _build_state()
    p = state.psych
    p.current_emotion = "skeptical_and_probing"
    p.trust_score = p.perceived_value_score = 70
    pressure = replay([], "सीटें कम हैं। Please अभी payment कर दीजिए।")
    assert pressure.reaction == "pressed"
    assert replay([], "अभी payment करने की ज़रूरत नहीं है।").reaction != "pressed"
    evaluate_pricing_and_gates(state, SyncTurnSignals(buyer_reaction=pressure.reaction, buyer_move="evaluate"))
    assert p.conversational_friction == 1
    assert p.current_emotion in ("skeptical_and_probing", "suspicious_and_defensive")
    apology = replay([], "Sorry, मैंने जल्दी की। आपकी बात समझ गया।")
    evaluate_pricing_and_gates(state, SyncTurnSignals(buyer_reaction=apology.reaction))
    assert p.conversational_friction == 0
