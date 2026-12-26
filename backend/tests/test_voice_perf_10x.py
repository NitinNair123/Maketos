"""Tests for 10x voice performance optimizations: MP3 compression & bounded LRU TTS cache."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.config import settings
from app.voice.sarvam_provider import (
    _TTS_AUDIO_CACHE,
    _TTS_CACHE_MAX_SIZE,
    SarvamVoiceProvider,
    clear_tts_audio_cache,
)


def _mock_response(audio_b64: str = "ZmFrZS1tcDMtYXVkaW8=") -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.raise_for_status = MagicMock()
    resp.json = MagicMock(return_value={"audios": [audio_b64]})
    return resp


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_tts_audio_cache()
    yield
    clear_tts_audio_cache()


@pytest.mark.asyncio
@pytest.mark.parametrize("model_name", ["bulbul:v4-flash", "bulbul:v3"])
async def test_mp3_codec_sent_and_audio_mpeg_returned(model_name: str):
    provider = SarvamVoiceProvider()
    fake_client = MagicMock()
    fake_client.post = AsyncMock(return_value=_mock_response())

    with (
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", model_name),
        patch.object(settings, "sarvam_tts_beta_model", ""),
    ):
        res = await provider.synthesize(
            text="Namaste, how can I help you today?",
            voice_id="shubh",
            language_code="hi-IN",
            emotion="guarded",
            tts_mode="fast",
        )

    assert res.mime_type == "audio/mpeg"
    assert res.audio_base64 == "ZmFrZS1tcDMtYXVkaW8="
    assert fake_client.post.await_count == 1
    sent_payload = fake_client.post.call_args.kwargs["json"]
    assert sent_payload["output_audio_codec"] == "mp3"
    assert sent_payload["model"] == model_name


@pytest.mark.asyncio
async def test_tts_lru_cache_hit_skips_http_and_bills_zero():
    provider = SarvamVoiceProvider()
    fake_client = MagicMock()
    fake_client.post = AsyncMock(return_value=_mock_response("Y2FjaGVkLW1wMw=="))

    with (
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", "bulbul:v4-flash"),
        patch.object(settings, "sarvam_tts_beta_model", ""),
    ):
        first = await provider.synthesize(
            text="Hello, welcome to the call!",
            voice_id="shubh",
            language_code="en-IN",
            emotion="guarded",
            tts_mode="fast",
        )
        second = await provider.synthesize(
            text="  Hello,   welcome to the call! ",
            voice_id="shubh",
            language_code="en-IN",
            emotion="guarded",
            tts_mode="fast",
        )

    assert fake_client.post.await_count == 1
    assert first.characters_billed > 0
    assert first.mime_type == "audio/mpeg"
    assert second.audio_base64 == "Y2FjaGVkLW1wMw=="
    assert second.mime_type == "audio/mpeg"
    assert second.characters_billed == 0
    assert second.latency_ms == 0
    assert second.use_browser_speech_fallback is False


@pytest.mark.asyncio
async def test_tts_lru_cache_eviction_caps_at_128():
    provider = SarvamVoiceProvider()
    fake_client = MagicMock()
    fake_client.post = AsyncMock(return_value=_mock_response())

    with (
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", "bulbul:v3"),
        patch.object(settings, "sarvam_tts_beta_model", ""),
    ):
        for i in range(_TTS_CACHE_MAX_SIZE + 12):
            await provider.synthesize(
                text=f"Short cached greeting number {i}.",
                voice_id="shubh",
                language_code="en-IN",
                emotion="guarded",
                tts_mode="fast",
            )

    assert len(_TTS_AUDIO_CACHE) == _TTS_CACHE_MAX_SIZE
    assert _TTS_CACHE_MAX_SIZE == 128
    # Oldest entries (0..11) should have been evicted; newest should remain.
    remaining_texts = [key[-1] for key in _TTS_AUDIO_CACHE.keys()]
    assert "short cached greeting number 0." not in remaining_texts
    assert f"short cached greeting number {_TTS_CACHE_MAX_SIZE + 11}." in remaining_texts


@pytest.mark.asyncio
async def test_long_phrases_over_180_chars_not_cached():
    provider = SarvamVoiceProvider()
    fake_client = MagicMock()
    fake_client.post = AsyncMock(return_value=_mock_response())
    long_text = "A" * 181

    with (
        patch("app.voice.sarvam_provider.get_shared_http_client", return_value=fake_client),
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch.object(settings, "sarvam_tts_model", "bulbul:v3"),
        patch.object(settings, "sarvam_tts_beta_model", ""),
    ):
        await provider.synthesize(
            text=long_text,
            voice_id="shubh",
            language_code="en-IN",
            emotion="guarded",
            tts_mode="fast",
        )
        await provider.synthesize(
            text=long_text,
            voice_id="shubh",
            language_code="en-IN",
            emotion="guarded",
            tts_mode="fast",
        )

    assert len(_TTS_AUDIO_CACHE) == 0
    assert fake_client.post.await_count == 2
