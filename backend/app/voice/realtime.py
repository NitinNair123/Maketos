"""Per-call Sarvam transports. Only authenticated server code sees provider credentials."""
import asyncio
import base64
import json
import logging
import re
import secrets
import time
from urllib.parse import urlencode

from websockets.asyncio.client import connect

from app.config import settings
from app.engines.speculator import SpeculatorRegistry
from app.voice.anticipation import forecast
from app.voice.base import TTSResult
from app.voice.sarvam_provider import _to_v4_speaker, emotion_to_bulbul_prosody, spoken_text

logger = logging.getLogger(__name__)
channels = {}
# Once the first audio packet has arrived the stream must never be replayed.
_WARM_FIRST_AUDIO_SECONDS = .85


def trim_leading_quiet(audio: str) -> str:
    """Remove up to 120 ms of leading mu-law silence, retaining 15 ms of onset."""
    raw = base64.b64decode(audio)
    # G.711 mu-law magnitude codes 112..127 correspond to very quiet samples.
    for pos, sample in enumerate(raw[:2160]):
        if (sample & 127) < 112:
            return base64.b64encode(raw[pos - 240:]).decode() if pos > 240 else audio
    return audio


async def open_provider(path, **params):
    return await connect(
        "wss://api.sarvam.ai/" + path + "?" + urlencode(params),
        additional_headers={"api-subscription-key": settings.sarvam_api_key.strip()},
        open_timeout=4, close_timeout=1, max_size=2**21,
    )


class VoiceChannel:
    def __init__(self, browser):
        self.id = secrets.token_hex(16)
        self.browser = browser
        self.lock = asyncio.Lock()
        self.output = None
        self.closed = False
        self.disabled = set()
        self.muted_turn = ""
        self.capture_id = 0
        self.final = None
        self.prefix = ""
        self.prediction = None
        self.drafts = SpeculatorRegistry()

    def clear_draft(self):
        self.prediction = None
        self.drafts.shutdown()

    def begin(self, resume=False):
        if resume:
            if not self.final or not self.final.done():
                raise ValueError("No unclaimed final to continue")
            self.prefix = self.final.result()
        else:
            self.prefix = ""
            self.clear_draft()
        self.capture_id += 1
        self.final = asyncio.get_running_loop().create_future()
        return self.final

    def matches_final(self, transcript: str) -> bool:
        """A text upload may be the browser returning the exact server STT result."""
        pending = self.final
        return bool(transcript.strip() and pending and pending.done() and not pending.cancelled()
                    and pending.exception() is None and transcript.strip() == pending.result().strip())

    async def claim(self, capture_id):
        if capture_id != self.capture_id or self.final is None:
            return None
        result = self.final
        self.final = None
        try:
            return await asyncio.wait_for(asyncio.shield(result), 1.6)
        except TimeoutError:
            return None

    async def warm(self):
        async with self.lock:
            if not self.closed and (self.output is None or self.output.close_code is not None):
                try:
                    self.output = await open_provider("text-to-speech/ws", model=settings.sarvam_tts_model,
                                                      send_completion_event="true")
                except Exception:
                    # Retry at first use, then fall back through the standard router.
                    self.output = None

    async def close(self):
        self.closed = True
        self.clear_draft()
        if self.output:
            await self.output.close()

    async def speak(self, turn, text, voice, emotion, deliver=None):
        # One writer preserves sentence order. Never replay a partially delivered sentence.
        async with self.lock:
            if turn == self.muted_turn:
                return TTSResult(None, "audio/pcm", "sarvam", voice.voice_id, 0, 0)
            if self.closed or turn in self.disabled:
                return None
            start = time.monotonic()
            first = None
            try:
                # A silent socket must not block all subsequent speech behind this lock.
                ready = self.output is not None and self.output.close_code is None
                async with asyncio.timeout(_WARM_FIRST_AUDIO_SECONDS if ready else 3.5) as deadline:
                    if self.output is None or self.output.close_code is not None:
                        self.output = await open_provider("text-to-speech/ws", model=settings.sarvam_tts_model,
                                                          send_completion_event="true")
                    lang = voice.language_code or "hi-IN"
                    config = dict(language_code=lang, speaker=_to_v4_speaker(voice.voice_id, lang),
                                  speech_sample_rate=16000, output_audio_codec="mulaw",
                                  min_buffer_size=30, pace=emotion_to_bulbul_prosody(emotion)["pace"])
                    await self.output.send(json.dumps({"type": "config", "data": config}))
                    speech = spoken_text(text, lang)
                    await self.output.send(json.dumps({"type": "text", "data": {"text": speech}}))
                    await self.output.send('{"type":"flush"}')
                    while True:
                        msg = json.loads(await self.output.recv())
                        data = msg.get("data", {})
                        if msg["type"] == "error":
                            raise ValueError("Voice configuration rejected")
                        if msg["type"] == "event" and data.get("event_type") == "final":
                            break
                        if msg["type"] == "audio" and data.get("audio"):
                            if first is None:
                                deadline.reschedule(asyncio.get_running_loop().time() + 9)
                            frame = dict(type="mulaw", turn=turn, text=text, audio=data["audio"])
                            if turn == self.muted_turn:
                                # Drain the provider to its final marker before reusing it.
                                first = first or int(1000 * (time.monotonic() - start))
                                continue
                            if deliver:
                                await deliver(frame)
                            else:
                                await self.browser.send_json(frame)
                            if first is None:
                                first = int(1000 * (time.monotonic() - start))
            except Exception as exc:
                logger.warning("Realtime synthesis interrupted (%s)", type(exc).__name__)
                if self.output:
                    await self.output.close()
                self.output = None
            if first is None:
                self.disabled.add(turn)
                return None
            return TTSResult(audio_base64=None, mime_type="audio/pcm", provider="sarvam",
                             voice_id=voice.voice_id, characters_billed=len(speech),
                             latency_ms=first, use_browser_speech_fallback=False)


def normalize_introduction(text: str, brand: str) -> str:
    """Repair observed name variants only in a self-introduction for this template."""
    if brand != "RankBoost":
        return text
    return re.sub(
        r"(?<!\w)ran[kg](?:booth|\s*(?:goose|boos))(?=\s+(?:से|se|here|speaking)(?!\w))", brand, text, count=1, flags=re.I
    )


async def listen(browser, language, channel, authorize, completed, *, brand="", anticipate=None):
    provider = await open_provider("speech-to-text-realtime/ws", model="saaras:v4",
                                   language_code=language.bcp47, mode=language.stt_mode,
                                   stream_type="fast", endpointing="manual", encoding="linear16", sample_rate=16000)
    active = None
    ending = False
    started = size = 0
    interrupted = False
    warmed = ""

    async def upload():
        nonlocal active, ending, started, size, interrupted, warmed, warm
        while True:
            msg = await asyncio.wait_for(browser.receive(), timeout=90)
            if msg["type"] == "websocket.disconnect":
                return
            raw = msg.get("bytes")
            if raw is not None:
                size += len(raw)
                if (not active or ending or not raw or len(raw) > 24000 or len(raw) % 2 or
                        size > min(32 * 32000, (time.monotonic() - started + 2) * 32000)):
                    raise ValueError("Invalid PCM frame")
                await provider.send(json.dumps(dict(event="audio_input", audio=base64.b64encode(raw).decode())))
            elif (msg.get("text") or "").startswith("mute:") and len(msg["text"]) <= 69:
                channel.muted_turn = msg["text"][5:]
            elif msg.get("text") in ("start", "resume") and not active:
                await authorize()
                if warm.done() and (channel.output is None or channel.output.close_code is not None):
                    warm = asyncio.create_task(channel.warm())
                active = (secrets.token_hex(12), channel.begin(msg["text"] == "resume"))
                started, size = time.monotonic(), 0
                interrupted, warmed = False, ""
                await provider.send('{"event":"speech_start"}')
            elif msg.get("text") in ("end", "end-interrupt") and active and not ending and size:
                ending = True
                interrupted = msg["text"] == "end-interrupt"
                await provider.send('{"event":"speech_end"}')
            else:
                raise ValueError("Unexpected capture event")

    async def download():
        nonlocal active, ending, warmed
        async for raw in provider:
            msg = json.loads(raw)
            event = msg.get("event")
            if event == "session.begin":
                await browser.send_json(dict(type="ready", channel=channel.id))
            elif event == "error":
                raise RuntimeError("Speech provider rejected input")
            elif active and event in ("transcript.partial", "transcript.final"):
                final = event == "transcript.final"
                text = msg.get("text", "").strip()
                if channel.capture_id == 1:
                    text = normalize_introduction(text, brand)
                combined = (channel.prefix + " " + text).strip() if text else ""
                key, future = active
                if final:
                    active, ending = None, False
                    future.set_result(combined)
                await browser.send_json(dict(type="final" if final else "partial", text=text, capture=channel.capture_id))
                # The private draft survives "resume" (a pause within the same
                # utterance). It never contains audio and has no commit authority.
                if anticipate and not channel.prediction and not warmed and combined and (
                    not final or (not future.cancelled() and channel.final is future)
                ):
                    guess = forecast(combined, final=False)
                    if guess:
                        # A pause can split an offer from its time or amount.
                        # When the decisive fragment arrives at speech_end there
                        # is no remaining speech to hide a slower text draft.
                        await anticipate(guess, key, interrupted, at_endpoint=ending or final)
                if channel.prediction:
                    if final and text:
                        await completed(combined, key, interrupted, True, False)
                    continue
                # Retain ordinary exact speculation for free-form turns.
                if not final and ending and not warmed and len(text.split()) >= 4:
                    warmed = text
                    await completed(combined, key, interrupted, False, True)
                elif final and text:
                    await completed(combined, key, interrupted, True, not warmed)

    warm = asyncio.create_task(channel.warm())
    tasks = [asyncio.create_task(upload()), asyncio.create_task(download())]
    try:
        async with asyncio.timeout(1800):
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
    finally:
        tasks.append(warm)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await provider.close()
