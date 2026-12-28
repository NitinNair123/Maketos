import numpy as np
import httpx
import pytest
import base64
import wave
import io

from app.engines.acoustics import acoustic_profile
from app.engines.delivery import DeliverySample, review_delivery, settings


def signal():
    time = np.arange(8 * 16000) / 16000
    def tone(frequency):
        return np.sin(2 * np.pi * np.cumsum(frequency) / 16000)
    flat = tone(150 + 0 * time)
    hesitant = flat * ((time % 2) < 1.35)
    varied = tone(150 + 35 * np.sin(3 * time))
    return (np.concatenate([hesitant, flat, varied]) * 6000).astype("<i2").tobytes()


def test_sections_separate_pitch_and_silence():
    start, middle, end = acoustic_profile(signal())
    assert start["pause_fraction_percent"] > 15
    assert middle["pause_fraction_percent"] < 3
    assert middle["pitch_span_semitones"] < 1
    assert end["pitch_span_semitones"] > 4
    assert acoustic_profile(bytes(64000)) == [{"limited_voicing": True}]


@pytest.mark.asyncio
async def test_review_retries_temporary_capacity_error(monkeypatch):
    monkeypatch.setattr("app.engines.delivery.speech_mask", lambda pcm, joins: np.repeat(np.abs(np.frombuffer(pcm,"<i2").reshape(-1,320)).max(axis=1)>0,320))
    attempts = []
    async def post(self, url, *, headers, json):
        attempts.append(url)
        schema = json["generationConfig"]["responseJsonSchema"]
        assert "confidence" not in str(schema)
        assert "confidence" not in json["contents"][0]["parts"][0]["text"]
        assert "pitch_span_semitones" in json["contents"][0]["parts"][0]["text"]
        assert json["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "audio/wav"
        result = '{"sections":[{"tone":"restrained","tone_cue":"even stress","fillers":1,"repetitions":0,"restarts":0,"confidence":1,"modulation":25,"tip":"Pause"},{"tone":"restrained","tone_cue":"even stress","fillers":1,"repetitions":0,"restarts":0,"confidence":5,"modulation":30,"tip":"Hold"},{"tone":"restrained","tone_cue":"even stress","fillers":1,"repetitions":0,"restarts":0,"confidence":99,"modulation":90,"tip":"Good"}],"assessable":true,"confidence":68,"modulation":55,"evidence":"Varies","exercise":"Pause"}'
        return httpx.Response(503 if len(attempts)==1 else 200, request=httpx.Request("POST", url),
                              json={"candidates":[{"content":{"parts":[{"text":result}]}}]})
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(settings, "gemini_api_key", "test")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1,2,16000,0,"NONE",""))
        w.writeframes(signal())
    sample = DeliverySample(consent=True, wav=base64.b64encode(buf.getvalue()).decode())
    d = await review_delivery(sample)
    assert len(attempts)==2 and attempts[0]==attempts[1]
    assert d["detector"] == "silero-v6.3" and "gemini-3.1-flash-lite" in attempts[0]
    assert len(d["sections"]) == 3
    assert d["sections"][0]["pause_fraction_percent"] > d["sections"][1]["pause_fraction_percent"]
    assert d["fluency"]["fillers"] == 3
    first, flat, varied = d["sections"]
    assert flat["confidence"] == varied["confidence"] > first["confidence"]
    assert flat["modulation"] < varied["modulation"]
    assert d["observations"]["speech_seconds"] > 20
    assert d["confidence_method"] == "continuity-v2"
    assert varied["tone"] == "restrained"
    assert d["status"]=="rated" and "wav" not in d
    monkeypatch.setattr(settings, "gemini_api_key", "")
    local = await review_delivery(sample)
    assert local["status"] == "local_only" and "score" not in local
    assert local["observations"]["highlights"] and "wav" not in local


def test_no_cross_turn_pause_and_offsets(monkeypatch):
    from app.engines.delivery import measure
    audio = signal()
    speech = np.ones(len(audio)//2, dtype=bool)
    speech[32000:48000] = False
    monkeypatch.setattr("app.engines.delivery.speech_mask", lambda *args: speech)
    sections, detector = measure(audio, [40000])
    assert detector == "silero-v6.3"
    assert sections[0]["pause_seconds"] == 0
    assert measure(audio, [])[0][0]["pause_seconds"] == 1
    assert sections[2]["start_s"] == 16 and sections[2]["end_s"] == 24
    with pytest.raises(ValueError):
        measure(audio, [40000, 100])


def test_missing_model_keeps_acoustic_review(monkeypatch):
    from app.engines.delivery import measure
    def missing(*args):
        raise FileNotFoundError()
    monkeypatch.setattr("app.engines.delivery.speech_mask", missing)
    sections, detector = measure(signal(), [])
    assert detector == "energy" and len(sections) == 3


def test_repeated_fades_and_microphone_gain():
    from app.engines.steadiness import continuity
    points = np.flatnonzero(np.arange(500) % 100 < 80)
    turns = np.zeros(500)
    levels = np.ones(500)*500
    steady = continuity(points, turns, levels)
    levels[np.arange(500) % 100 >= 65] *= .2
    fading = continuity(points, turns, levels)
    assert fading["endings_measured"] == 4
    assert fading["ending_drop_db"] > 10
    assert fading["confidence"] < steady["confidence"]
    assert continuity(points, turns, levels*2) == fading
    joined = continuity(points, np.arange(500)//100, levels)
    assert joined["ending_drop_db"] is None
    assert joined["confidence"] > fading["confidence"]
