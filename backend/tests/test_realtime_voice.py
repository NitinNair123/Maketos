import asyncio

import pytest

from app.voice.realtime import VoiceChannel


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
