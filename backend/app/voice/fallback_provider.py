"""Groq Free-Tier Whisper STT + Zero-Credit Browser TTS Fallback."""

import time
import httpx
from app.config import settings
from app.voice.base import STTProvider, STTResult, TTSProvider, TTSResult


class GroqWhisperSTTProvider(STTProvider):
    async def transcribe(self, audio_bytes: bytes, filename: str, language_hint: str = "hinglish") -> STTResult:
        start = time.perf_counter()
        headers = {"Authorization": f"Bearer {settings.groq_api_key.strip()}"}
        files = {"file": (filename or "utterance.webm", audio_bytes, "audio/webm")}
        data = {
            "model": "whisper-large-v3-turbo",
            "prompt": (
                "Indian sales conversation in Romanized Hinglish and English. "
                "Terms: ₹, rupees, hazaar, lakh, EMI, JEE, Allen, PhysicsWallah, dekhiye, achha, theek hai, bhaiya, sir."
            ),
            "response_format": "json",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers=headers,
                data=data,
                files=files,
            )
            resp.raise_for_status()
            transcript = (resp.json().get("text") or "").strip()
            return STTResult(
                transcript=transcript,
                provider="groq_whisper",
                latency_ms=int((time.perf_counter() - start) * 1000),
            )


class BrowserFallbackTTSProvider(TTSProvider):
    async def synthesize(
        self,
        text: str,
        voice_id: str,
        language_code: str = "en-IN",
        emotion: str = "guarded",
    ) -> TTSResult:
        return TTSResult(
            audio_base64=None,
            mime_type="text/plain",
            provider="browser_fallback",
            voice_id=voice_id,
            characters_billed=0,
            latency_ms=0,
            use_browser_speech_fallback=True,
        )
