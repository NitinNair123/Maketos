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
    attempts = []
    async def post(self, url, *, headers, json):
        attempts.append(url)
        assert "pitch_span_semitones" in json["contents"][0]["parts"][0]["text"]
        assert json["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "audio/wav"
        result = '{"assessable":true,"confidence":68,"modulation":55,"evidence":"Varies","exercise":"Pause"}'
        return httpx.Response(503 if len(attempts)==1 else 200, request=httpx.Request("POST", url),
                              json={"candidates":[{"content":{"parts":[{"text":result}]}}]})
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(settings, "gemini_api_key", "test")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1,2,16000,0,"NONE",""))
        w.writeframes(signal())
    d = await review_delivery(DeliverySample(consent=True,wav=base64.b64encode(buf.getvalue()).decode()))
    assert len(attempts)==2 and attempts[0]==attempts[1]
    assert len(d["sections"]) == 3
    assert d["sections"][0]["pause_fraction_percent"] > d["sections"][1]["pause_fraction_percent"]
    assert d["status"]=="rated" and "wav" not in d
