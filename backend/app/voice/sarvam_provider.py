"""Sarvam AI STT (Saarika) & TTS (Bulbul) Provider for Native Hinglish & Indian Accents."""

import time
import httpx
from app.config import settings
from app.voice.base import STTProvider, STTResult, TTSProvider, TTSResult


class SarvamVoiceProvider(STTProvider, TTSProvider):
    BASE_URL = "https://api.sarvam.ai"

    async def transcribe(self, audio_bytes: bytes, filename: str, language_hint: str = "hi-IN") -> STTResult:
        start = time.perf_counter()
        headers = {"api-subscription-key": settings.sarvam_api_key.strip()}
        files = {"file": (filename or "utterance.webm", audio_bytes, "audio/webm")}
        data = {
            "model": "saarika:v2",
            "language_code": "hi-IN" if language_hint == "hinglish" else "en-IN",
            "with_timestamps": "false",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{self.BASE_URL}/speech-to-text", headers=headers, data=data, files=files)
            resp.raise_for_status()
            payload = resp.json()
            transcript = (payload.get("transcript") or "").strip()
            return STTResult(
                transcript=transcript,
                provider="sarvam",
                latency_ms=int((time.perf_counter() - start) * 1000),
            )

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        language_code: str = "hi-IN",
        emotion: str = "guarded",
    ) -> TTSResult:
        start = time.perf_counter()
        pace = 1.08 if "impatient" in emotion or "irritated" in emotion else 1.0
        headers = {
            "api-subscription-key": settings.sarvam_api_key.strip(),
            "Content-Type": "application/json",
        }
        payload = {
            "inputs": [text[:500]],
            "target_language_code": language_code or "hi-IN",
            "speaker": voice_id or "shubh",
            "pace": pace,
            "speech_sample_rate": 22050,
            "enable_preprocessing": True,
            "model": "bulbul:v3",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{self.BASE_URL}/text-to-speech", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            audios = data.get("audios") or []
            b64_wav = audios[0] if audios else None
            return TTSResult(
                audio_base64=b64_wav,
                mime_type="audio/wav",
                provider="sarvam",
                voice_id=voice_id,
                characters_billed=len(text[:500]),
                latency_ms=int((time.perf_counter() - start) * 1000),
                use_browser_speech_fallback=b64_wav is None,
            )
