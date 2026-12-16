"""ElevenLabs Flash v2.5 Low-Latency TTS Provider (0.5x character credit cost)."""

import base64
import time
import httpx
from app.config import settings
from app.voice.base import TTSProvider, TTSResult


class ElevenLabsTTSProvider(TTSProvider):
    BASE_URL = "https://api.elevenlabs.io/v1"

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        language_code: str = "en-IN",
        emotion: str = "guarded",
    ) -> TTSResult:
        start = time.perf_counter()
        # Lower stability + style boost gives natural human cadence and emotion
        is_intense = any(k in emotion for k in ("impatient", "irritated", "hanging_up", "suspicious"))
        stability = 0.30 if is_intense else 0.42
        style = 0.55 if is_intense else 0.35
        headers = {
            "xi-api-key": settings.elevenlabs_api_key.strip(),
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
        }
        payload = {
            "text": text[:600],
            "model_id": settings.elevenlabs_model_id,
            "voice_settings": {
                "stability": stability,
                "similarity_boost": 0.78,
                "style": style,
                "use_speaker_boost": True,
            },
        }
        url = f"{self.BASE_URL}/text-to-speech/{voice_id}?optimize_streaming_latency=3"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            audio_b64 = base64.b64encode(resp.content).decode("ascii")
            return TTSResult(
                audio_base64=audio_b64,
                mime_type="audio/mpeg",
                provider="elevenlabs",
                voice_id=voice_id,
                characters_billed=len(text[:600]),
                latency_ms=int((time.perf_counter() - start) * 1000),
                use_browser_speech_fallback=False,
            )
