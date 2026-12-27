"""Sarvam Dictate (POST https://api.sarvam.ai/v2/dictate) Engine for Post-Call Voice CRM Notes.

Transforms short voice reflections (up to 30s) into clean, formatted, filler-free CRM notes
across English and 22 Indian languages (with `auto` detection and `codemix` Hinglish support).
"""

from __future__ import annotations

import json
import logging
import time

from app.config import settings
from app.http_pool import get_shared_http_client
from app.voice.sarvam_provider import _normalize_audio_for_sarvam

logger = logging.getLogger(__name__)

_DICTATE_URL = "https://api.sarvam.ai/v2/dictate"
_DICTATE_COOLDOWN_S = 60.0
_dictate_cooldown_until: float = 0.0

_LANG_MAP = {
    "auto": "auto",
    "hinglish": "hi-IN",
    "english": "en-IN",
    "hindi": "hi-IN",
    "tamil": "ta-IN",
    "telugu": "te-IN",
    "kannada": "kn-IN",
    "bengali": "bn-IN",
    "marathi": "mr-IN",
    "gujarati": "gu-IN",
    "malayalam": "ml-IN",
    "punjabi": "pa-IN",
    "odia": "or-IN",
    "od-in": "or-IN",
}


def reset_dictate_cooldown() -> None:
    global _dictate_cooldown_until
    _dictate_cooldown_until = 0.0


def _resolve_language_code(language_code: str | None) -> tuple[str, str | None]:
    raw = (language_code or "auto").strip()
    lower = raw.lower()
    if lower in _LANG_MAP:
        mapped = _LANG_MAP[lower]
        mode = "codemix" if lower in ("hinglish", "auto", "hi-in") else None
        return mapped, mode
    if raw.endswith("-IN") and len(raw) == 5:
        mode = "codemix" if raw == "hi-IN" else None
        return raw, mode
    return "auto", "codemix"


async def dictate_post_call_note(
    audio_bytes: bytes,
    filename: str = "note.webm",
    language_code: str = "auto",
    vocabulary: list[str] | None = None,
    context: str = "",
) -> dict:
    """Call Sarvam Dictate REST API (`/v2/dictate`) to produce a clean, filler-free post-call note."""
    global _dictate_cooldown_until
    start = time.perf_counter()
    resolved_lang, mode = _resolve_language_code(language_code)

    if not audio_bytes:
        return {
            "formatted_text": "",
            "raw_transcript": "",
            "corrections": [],
            "language_code": resolved_lang,
            "model": "local_fallback",
            "request_id": None,
            "provider": "local_fallback",
            "latency_ms": 0,
        }

    api_key = (settings.sarvam_api_key or "").strip()
    if not api_key or time.monotonic() < _dictate_cooldown_until:
        return {
            "formatted_text": "",
            "raw_transcript": "",
            "corrections": [],
            "language_code": resolved_lang,
            "model": "local_fallback",
            "request_id": None,
            "provider": "local_fallback",
            "latency_ms": int((time.perf_counter() - start) * 1000),
            "fallback_reason": "no_api_key" if not api_key else "cooldown",
        }

    wav_bytes, norm_name, norm_mime = await _normalize_audio_for_sarvam(audio_bytes, filename)
    form_data: dict[str, str] = {"language_code": resolved_lang}
    if mode:
        form_data["mode"] = mode
    clean_vocab = [v.strip()[:60] for v in (vocabulary or []) if v and v.strip()][:12]
    if clean_vocab:
        form_data["vocabulary"] = json.dumps([{"word": term} for term in clean_vocab], ensure_ascii=False)
    if context and context.strip():
        form_data["context"] = json.dumps({"reference": context.strip()[:240]}, ensure_ascii=False)

    try:
        client = get_shared_http_client()
        resp = await client.post(
            _DICTATE_URL,
            headers={"api-subscription-key": api_key},
            files={"file": (norm_name, wav_bytes, norm_mime)},
            data=form_data,
            timeout=25.0,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        if resp.status_code in (401, 403, 429):
            _dictate_cooldown_until = time.monotonic() + _DICTATE_COOLDOWN_S
            logger.warning("Sarvam Dictate returned HTTP %s; entering 60s cooldown", resp.status_code)
            return {
                "formatted_text": "",
                "raw_transcript": "",
                "corrections": [],
                "language_code": resolved_lang,
                "model": settings.sarvam_dictate_model,
                "request_id": None,
                "provider": "local_fallback",
                "latency_ms": latency_ms,
                "fallback_reason": f"http_{resp.status_code}",
            }
        resp.raise_for_status()
        payload = resp.json()
        formatted = (payload.get("text") or payload.get("transcript") or "").strip()
        if not formatted:
            raise ValueError("No dictated text returned")
        raw_transcript = (payload.get("transcript") or formatted).strip()
        corrections = payload.get("corrections") if isinstance(payload.get("corrections"), list) else []
        return {
            "formatted_text": formatted,
            "raw_transcript": raw_transcript,
            "corrections": corrections,
            "language_code": payload.get("language_code") or resolved_lang,
            "model": payload.get("model") or settings.sarvam_dictate_model,
            "request_id": payload.get("request_id"),
            "provider": "sarvam_dictate",
            "latency_ms": latency_ms,
            "audio_duration_s": (payload.get("usage") or {}).get("audio_duration_s"),
        }
    except Exception as exc:
        logger.warning("Sarvam Dictate failed: %s", exc)
        return {
            "formatted_text": "",
            "raw_transcript": "",
            "corrections": [],
            "language_code": resolved_lang,
            "model": settings.sarvam_dictate_model,
            "request_id": None,
            "provider": "local_fallback",
            "latency_ms": int((time.perf_counter() - start) * 1000),
            "fallback_reason": "request_error",
        }
