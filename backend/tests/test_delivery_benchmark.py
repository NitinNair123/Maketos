"""Synthetic fixtures only, no network access or paid provider credentials."""
import json
import httpx
import pytest
from scripts import benchmark_delivery as bench


def test_network_is_explicit_and_hume_needs_second_switch(monkeypatch):
    monkeypatch.setattr(bench, "dotenv_values", lambda p: {})
    monkeypatch.setenv("HUME_API_KEY", "dummy")
    monkeypatch.delenv("PITCHCRAFT_HUME_BENCHMARK", raising=False)
    assert bench.provider_key("offline", False) == ""
    for provider in ("hume", "gpt", "gemini"):
        with pytest.raises(ValueError, match="Network disabled"):
            bench.provider_key(provider, False)
    with pytest.raises(ValueError, match="Hume disabled"):
        bench.provider_key("hume", True)


def test_rejects_unexpected_audio_before_network(tmp_path):
    (tmp_path / "t0v0.wav").write_bytes(b"wrong recording")
    with pytest.raises(ValueError, match="Unexpected audio"):
        bench.load_clips(tmp_path)


@pytest.mark.asyncio
async def test_gpt_audio_only_and_text_output():
    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == "gpt-audio-1.5"
        assert body["modalities"] == ["text"] and body["store"] is False
        parts = body["messages"][0]["content"]
        assert "pitch_span_semitones" in parts[0]["text"]
        assert parts[1]["input_audio"] == {"format":"wav", "data":"YWJj"}
        rating = dict(assessable=True, confidence=60, modulation=35, evidence="Even pitch", exercise="Vary pace")
        return httpx.Response(200, json={"choices":[{"message":{"content":json.dumps(rating)}}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await bench.gpt(client, "dummy", "YWJj", [{"pitch_span_semitones": 0.4}])
    assert result["modulation"] == 35
    assert "evidence" not in result


@pytest.mark.asyncio
async def test_hume_weighting_and_distinct_scale():
    def respond(request):
        assert request.headers["X-Hume-Api-Key"] == "dummy"
        assert b'filename="speech.wav"' in request.content
        def window(a,b,prob):
            return dict(utterance_id=1, audio_start_ms=a, audio_end_ms=b,
                        voice_attributes=[{"name":"monotone", "probability":prob}])
        return httpx.Response(200, json={"measurements":[window(5,15,0.2), window(0,10,0.8)]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await bench.hume(client,"dummy","YWJj")
    assert result == {"status":"measured", "attributes":{"monotone":0.6}}
    assert bench.hume_metrics({"measurements":[]})["status"] == "insufficient"


def test_missing_result_not_counted_as_zero():
    stats = bench.summary({"t0v0.wav":{"confidence":60},"t0v1.wav":{"confidence":70},
                           "t0v2.wav":{"status":"unavailable"}})
    assert stats == {"confidence":{"pairs":1, "ties":0, "expected_direction":1, "mean_change":10}}
