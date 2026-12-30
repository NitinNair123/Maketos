"""Google Gemini Interactions API Voice Providers (STT + TTS) using pure httpx."""

import base64
import time
from app.config import settings
from app.engines.languages import get_language_spec
from app.http_pool import get_shared_http_client
from app.voice.base import STTProvider, STTResult, TTSProvider, TTSResult

_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

_EMOTION_STYLES: dict[str, str] = {
    "guarded": "reserved, slightly skeptical, natural phone call tone",
    "skeptical": "doubtful and unconvinced, brief conversational pace",
    "busy": "hurried, distracted, crisp short phrases",
    "annoyed": "impatient and clipped, restrained frustration",
    "frustrated": "tense and tired of being pitched, firm tone",
    "curious": "mildly interested and attentive, relaxed pace",
    "warming": "open and thoughtful, warmer conversational tone",
    "warm": "friendly, reassuring, natural everyday speech",
    "engaged": "interested and asking practical questions, steady pace",
    "convinced": "decisive, calm, ready to move forward",
    "neutral": "natural everyday Indian phone caller",
}


def _guess_audio_mime(filename: str) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".wav"):
        return "audio/wav"
    if lower.endswith(".mp3"):
        return "audio/mp3"
    if lower.endswith(".ogg"):
        return "audio/ogg"
    if lower.endswith(".m4a") or lower.endswith(".mp4"):
        return "audio/mp4"
    return "audio/webm"


def _extract_model_output_text(payload: dict) -> str:
    parts: list[str] = []
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "text":
                txt = str(item.get("text") or "").strip()
                if txt:
                    parts.append(txt)
    return " ".join(parts).strip()


def _extract_last_audio(payload: dict) -> tuple[str | None, str]:
    audio_b64: str | None = None
    mime_type = "audio/wav"
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "audio" and item.get("data"):
                audio_b64 = str(item["data"])
                if item.get("mime_type"):
                    mime_type = str(item["mime_type"])
    return audio_b64, mime_type


class GeminiSTTProvider(STTProvider):
    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "utterance.webm",
        language_hint: str = "hinglish",
    ) -> STTResult:
        api_key = settings.gemini_api_key.strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured for Gemini STT.")
        start = time.perf_counter()
        lang_spec = get_language_spec(language_hint)
        lang_codes = ["en-IN", "hi-IN"] if lang_spec.code == "hinglish" else [lang_spec.bcp47]
        mime = _guess_audio_mime(filename)
        payload = {
            "model": settings.gemini_stt_model,
            "store": False,
            "input": [
                {
                    "type": "audio",
                    "data": base64.b64encode(audio_bytes).decode("ascii"),
                    "mime_type": mime,
                }
            ],
            "generation_config": {
                "transcription_config": {
                    "mode": "smart",
                    "language_codes": lang_codes,
                }
            },
        }
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }
        client = get_shared_http_client()
        resp = await client.post(_INTERACTIONS_URL, headers=headers, json=payload, timeout=20.0)
        resp.raise_for_status()
        transcript = _extract_model_output_text(resp.json())
        return STTResult(
            transcript=transcript,
            provider="gemini_transcribe",
            latency_ms=int((time.perf_counter() - start) * 1000),
        )


class GeminiTTSProvider(TTSProvider):
    async def synthesize(
        self,
        text: str,
        voice_id: str,
        language_code: str = "en-IN",
        emotion: str = "guarded",
    ) -> TTSResult:
        api_key = settings.gemini_api_key.strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured for Gemini TTS.")
        start = time.perf_counter()
        chosen_voice = (voice_id or "Kore").strip() or "Kore"
        style = _EMOTION_STYLES.get((emotion or "").strip().lower(), _EMOTION_STYLES["neutral"])
        payload = {
            "model": settings.gemini_tts_model,
            "store": False,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": style,
                                }
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {
                "speech_config": [{"voice": chosen_voice}],
            },
        }
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }
        client = get_shared_http_client()
        resp = await client.post(_INTERACTIONS_URL, headers=headers, json=payload, timeout=20.0)
        resp.raise_for_status()
        audio_b64, mime_type = _extract_last_audio(resp.json())
        if not audio_b64:
            raise RuntimeError("Gemini TTS returned no audio data.")
        return TTSResult(
            audio_base64=audio_b64,
            mime_type=mime_type,
            provider="gemini_tts",
            voice_id=chosen_voice,
            characters_billed=len(text),
            latency_ms=int((time.perf_counter() - start) * 1000),
            use_browser_speech_fallback=False,
        )
