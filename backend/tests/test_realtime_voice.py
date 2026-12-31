import asyncio
import base64

import pytest

from app.voice.realtime import VoiceChannel, trim_leading_quiet


@pytest.mark.asyncio
async def test_claim_only_uses_exact_capture_once():
    channel = VoiceChannel(None)
    first = channel.begin()
    first.set_result("old")
    final = channel.begin()
    assert await channel.claim(1) is None
    waiting = asyncio.create_task(channel.claim(2))
    await asyncio.sleep(0)
    assert not waiting.done()
    assert await channel.claim(2) is None
    final.set_result("the actual price is different")
    assert await waiting == "the actual price is different"


@pytest.mark.asyncio
async def test_close_before_audio_does_not_try_paid_synthesis():
    channel = VoiceChannel(None)
    await channel.close()
    assert await channel.speak("turn", "test", None, "") is None


@pytest.mark.asyncio
async def test_only_unclaimed_completed_segments_can_be_joined():
    channel = VoiceChannel(None)
    with pytest.raises(ValueError):
        channel.begin(resume=True)
    first = channel.begin()
    with pytest.raises(ValueError):
        channel.begin(resume=True)
    first.set_result("Hi, this is Priya.")
    second = channel.begin(resume=True)
    assert channel.prefix == "Hi, this is Priya."
    second.set_result(channel.prefix + " Is it a good time?")
    assert await channel.claim(2) == "Hi, this is Priya. Is it a good time?"
    with pytest.raises(ValueError):
        channel.begin(resume=True)
    channel.begin()
    assert not channel.prefix


def test_trim_only_quiet_prefix_and_leave_onset():
    raw = b"\xff" * 1600 + b"\x10" * 2400
    trimmed = trim_leading_quiet(base64.b64encode(raw).decode())
    assert base64.b64decode(trimmed) == raw[1360:]
    assert trim_leading_quiet(trimmed) == trimmed
    silence = base64.b64encode(b"\xff" * 4096).decode()
    assert trim_leading_quiet(silence) == silence


@pytest.mark.asyncio
async def test_stream_recognition_label_needs_matching_final_on_this_channel():
    channel = VoiceChannel(None)
    pending = channel.begin()
    assert not channel.matches_final("different")
    pending.set_result("क्या अभी बात कर सकते हैं?")
    assert channel.matches_final("क्या अभी बात कर सकते हैं?")
    assert not channel.matches_final("Typed over the same socket")
    assert not channel.matches_final("")
    assert await channel.claim(1)
    assert not channel.matches_final("क्या अभी बात कर सकते हैं?")
    channel.begin().cancel()
    assert not channel.matches_final("anything")


@pytest.mark.asyncio
async def test_gemini_voice_retries_stall_only_before_first_token(monkeypatch):
    import asyncio
    from app.engines.llm_client import llm_router

    calls = []

    async def stream():
        calls.append("started")
        if len(calls) == 1:
            try:
                await asyncio.sleep(60)
            finally:
                calls.append("closed")
        yield "first"
        raise TimeoutError("interrupted after speaking")

    monkeypatch.setattr(llm_router, "_stream_gemini", stream)
    chunks = []
    with pytest.raises(TimeoutError):
        async for chunk in llm_router._gemini_voice_tokens(first_token_seconds=0.02):
            chunks.append(chunk)
    assert chunks == ["first"]
    assert calls == ["started", "closed", "started"]


@pytest.mark.asyncio
async def test_gemini_voice_limits_silent_attempts(monkeypatch):
    import asyncio
    from app.engines.llm_client import llm_router

    calls = []

    async def stream():
        calls.append(1)
        await asyncio.sleep(60)
        yield "late"

    monkeypatch.setattr(llm_router, "_stream_gemini", stream)
    with pytest.raises(TimeoutError):
        await anext(llm_router._gemini_voice_tokens(first_token_seconds=0.02))
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_voice_routes_stalled_gemini_to_available_sarvam_without_retry(monkeypatch):
    import asyncio
    from app.engines import llm_client

    calls = []
    router = llm_client.LLMRouter()
    monkeypatch.setattr(llm_client.settings, "gemini_api_key", "test")
    monkeypatch.setattr(llm_client.settings, "sarvam_api_key", "test")
    monkeypatch.setattr(llm_client, "_VOICE_FAILOVER_SECONDS", 0.02)

    async def delayed(**kwargs):
        calls.append("gemini")
        try:
            await asyncio.sleep(60)
            yield "late"
        finally:
            calls.append("cancelled")

    async def backup(**kwargs):
        calls.append("sarvam")
        yield "ठीक है"

    monkeypatch.setattr(router, "_stream_gemini", delayed)
    monkeypatch.setattr(router, "_stream_sarvam", backup)
    stream = router.generate_stream("prompt", [], provider_order_override=["gemini", "sarvam"])
    assert [item async for item in stream] == [("ठीक है", "sarvam")]
    assert calls == ["gemini", "cancelled", "sarvam"]


@pytest.mark.asyncio
@pytest.mark.parametrize("late", [True, False])
async def test_resumed_slot_draft_knows_if_speech_has_ended(monkeypatch, late):
    """The same slot can arrive during speech or after a mid-sentence pause."""
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.voice import realtime

    heard = []
    incoming = asyncio.Queue()
    browser = SimpleNamespace(receive=incoming.get, send_json=AsyncMock())
    channel = VoiceChannel(browser)
    channel.begin().set_result("Okay, can I call you back tomorrow evening?")
    monkeypatch.setattr(channel, "warm", AsyncMock())
    incoming.put_nowait({"type": "websocket.receive", "text": "resume"})
    incoming.put_nowait({"type": "websocket.receive", "bytes": bytes(640)})
    if late:
        incoming.put_nowait({"type": "websocket.receive", "text": "end"})

    class Speech:
        def __init__(self):
            self.ready = asyncio.Event()

        async def send(self, payload):
            if json.loads(payload)["event"] == ("speech_end" if late else "audio_input"):
                self.ready.set()

        async def __aiter__(self):
            await self.ready.wait()
            yield json.dumps({"event": "transcript.partial", "text": "पाँच बज"})

        async def close(self):
            pass

    monkeypatch.setattr(realtime, "open_provider", AsyncMock(return_value=Speech()))

    async def anticipate(guess, key, interrupted, *, at_endpoint):
        heard.append((guess.kind, at_endpoint))

    await asyncio.wait_for(realtime.listen(
        browser, SimpleNamespace(bcp47="hi-IN", stt_mode="codemix"), channel,
        AsyncMock(), AsyncMock(), anticipate=anticipate,
    ), timeout=2)
    assert heard == [("callback", late)]
    assert not channel.final.done()
    await channel.close()
