"""Sarvam Content Studio Voice Cloning Engine.

Provides async helpers for listing, creating, deleting, and synthesizing cloned
voices using the shared HTTP connection pool and a 60s failure cooldown on
HTTP 401/403/429 responses.
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import time
from urllib.parse import quote

from app.config import settings
from app.http_pool import get_shared_http_client

logger = logging.getLogger(__name__)

_DEFAULT_BASE_URL = "https://api.sarvam.ai"
_COOLDOWN_S = 60.0
_cooldown_until: float = 0.0


def reset_content_studio_cooldown() -> None:
    """Clear the Content Studio failure cooldown timer."""
    global _cooldown_until
    _cooldown_until = 0.0


def _in_cooldown() -> bool:
    return time.monotonic() < _cooldown_until


def _trigger_cooldown(status_code: int, operation: str) -> None:
    global _cooldown_until
    _cooldown_until = time.monotonic() + _COOLDOWN_S
    logger.warning(
        "Content Studio %s returned HTTP %s; entering %ss cooldown",
        operation,
        status_code,
        int(_COOLDOWN_S),
    )


def _get_base_url() -> str:
    configured = getattr(settings, "sarvam_content_studio_base_url", None)
    base = (configured or _DEFAULT_BASE_URL).strip()
    return (base or _DEFAULT_BASE_URL).rstrip("/")


def _get_api_key() -> str:
    return (settings.sarvam_api_key or "").strip()


def _headers(api_key: str, content_type: str | None = None) -> dict[str, str]:
    headers = {"api-subscription-key": api_key}
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _extract_voices(payload: object) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("voices", "data", "items"):
            candidate = payload.get(key)
            if isinstance(candidate, dict):
                return _extract_voices(candidate)
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, dict)]
    return []


async def list_cloned_voices() -> list[dict]:
    """List cloned voices from Sarvam Content Studio."""
    api_key = _get_api_key()
    if not api_key or _in_cooldown():
        return []

    url = f"{_get_base_url()}/voices"
    try:
        client = get_shared_http_client()
        resp = await client.get(
            url,
            headers=_headers(api_key),
            timeout=15.0,
        )
        if resp.status_code in (401, 403, 429):
            _trigger_cooldown(resp.status_code, "list_cloned_voices")
            return []
        if resp.status_code != 200:
            logger.warning("Content Studio list_cloned_voices returned HTTP %s", resp.status_code)
            return []
        return _extract_voices(resp.json())
    except Exception as exc:
        logger.warning("Content Studio list_cloned_voices failed: %s", exc)
        return []


async def create_cloned_voice(
    audio_bytes: bytes,
    filename: str,
    name: str,
    description: str = "",
    language: str = "en-IN",
) -> dict:
    """Create a cloned voice via multipart POST to Sarvam Content Studio."""
    api_key = _get_api_key()
    if not api_key:
        return {
            "ok": False,
            "status": "missing_api_key",
            "message": "SARVAM_API_KEY is not configured.",
        }
    if _in_cooldown():
        return {
            "ok": False,
            "status": "cooldown",
            "message": "Content Studio API temporarily in cooldown; try again shortly.",
        }
    if not audio_bytes:
        return {
            "ok": False,
            "status": "invalid_input",
            "message": "Audio sample is empty.",
        }

    safe_filename = (filename or "voice_sample.wav").strip() or "voice_sample.wav"
    guessed_type, _ = mimetypes.guess_type(safe_filename)
    content_type = guessed_type or "audio/wav"

    url = f"{_get_base_url()}/voices/create"
    try:
        client = get_shared_http_client()
        resp = await client.post(
            url,
            headers=_headers(api_key),
            files={"file": (safe_filename, audio_bytes, content_type)},
            data={"name": (name or "").strip(), "language": language},
            timeout=30.0,
        )
        if resp.status_code in (401, 403, 429):
            _trigger_cooldown(resp.status_code, "create_cloned_voice")
            return {
                "ok": False,
                "status": "provider_error",
                "http_status": resp.status_code,
            }
        if resp.status_code not in (200, 201):
            logger.warning("Content Studio create_cloned_voice returned HTTP %s", resp.status_code)
            return {
                "ok": False,
                "status": "provider_error",
                "http_status": resp.status_code,
                "message": resp.text[:200],
            }
        try:
            data = resp.json()
        except Exception:
            data = {}
        voice = data.get("data", data)
        if not isinstance(voice, dict) or not voice.get("voice_id"):
            return {"ok": False, "status": "provider_error", "message": "Missing voice ID"}
        return {
            "ok": True,
            "status": "created",
            "voice": {"name": name, **voice},
        }
    except Exception as exc:
        logger.warning("Content Studio create_cloned_voice failed: %s", exc)
        return {
            "ok": False,
            "status": "provider_error",
            "message": str(exc)[:180],
        }


async def delete_cloned_voice(voice_id: str) -> dict:
    """Delete a cloned voice from Sarvam Content Studio."""
    clean_id = (voice_id or "").strip()
    if not clean_id:
        return {
            "ok": False,
            "status": "invalid_input",
            "message": "voice_id is required.",
        }

    api_key = _get_api_key()
    if not api_key:
        return {
            "ok": False,
            "status": "missing_api_key",
            "voice_id": clean_id,
            "message": "SARVAM_API_KEY is not configured.",
        }
    if _in_cooldown():
        return {
            "ok": False,
            "status": "cooldown",
            "voice_id": clean_id,
            "message": "Content Studio API temporarily in cooldown; try again shortly.",
        }

    url = f"{_get_base_url()}/voices/{quote(clean_id, safe='')}"
    try:
        client = get_shared_http_client()
        resp = await client.delete(
            url,
            headers=_headers(api_key),
            timeout=15.0,
        )
        if resp.status_code in (401, 403, 429):
            _trigger_cooldown(resp.status_code, "delete_cloned_voice")
            return {
                "ok": False,
                "status": "provider_error",
                "voice_id": clean_id,
                "http_status": resp.status_code,
            }
        if resp.status_code not in (200, 202, 204):
            logger.warning("Content Studio delete_cloned_voice returned HTTP %s", resp.status_code)
            return {
                "ok": False,
                "status": "provider_error",
                "voice_id": clean_id,
                "http_status": resp.status_code,
            }
        return {
            "ok": True,
            "status": "deleted",
            "voice_id": clean_id,
        }
    except Exception as exc:
        logger.warning("Content Studio delete_cloned_voice failed: %s", exc)
        return {
            "ok": False,
            "status": "provider_error",
            "voice_id": clean_id,
            "message": str(exc)[:180],
        }


async def synthesize_cloned_voice(
    text: str,
    voice_id: str,
    language_code: str = "hi-IN",
) -> tuple[str | None, str, int]:
    """Synthesize speech using a cloned voice in Sarvam Content Studio.

    Returns (audio_base64, mime_type, latency_ms).
    """
    t0 = time.monotonic()
    clean_text = (text or "").strip()
    clean_voice_id = (voice_id or "").strip()
    api_key = _get_api_key()
    if not api_key or not clean_text or not clean_voice_id or _in_cooldown():
        return None, "audio/wav", int((time.monotonic() - t0) * 1000)

    url = f"{_get_base_url()}/voices/clone"
    payload = {
        "text": clean_text,
        "voice_id": clean_voice_id,
        "language_code": (language_code or "hi-IN").strip() or "hi-IN",
    }
    try:
        client = get_shared_http_client()
        resp = await client.post(
            url,
            headers=_headers(api_key),
            files={key: (None, value) for key, value in payload.items()},
            timeout=20.0,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        if resp.status_code in (401, 403, 429):
            _trigger_cooldown(resp.status_code, "synthesize_cloned_voice")
            return None, "audio/wav", latency_ms
        if resp.status_code != 200:
            logger.warning("Content Studio synthesize_cloned_voice returned HTTP %s", resp.status_code)
            return None, "audio/wav", latency_ms

        resp_content_type = (resp.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if resp_content_type.startswith("audio/"):
            if not resp.content:
                return None, resp_content_type, latency_ms
            return base64.b64encode(resp.content).decode("ascii"), resp_content_type, latency_ms

        data = resp.json()
        mime_type = str(data.get("mime_type") or data.get("content_type") or "audio/wav")
        audio_b64: str | None = None
        if isinstance(data.get("audio_b64"), str) and data["audio_b64"]:
            audio_b64 = data["audio_b64"]
        elif isinstance(data.get("audio_base64"), str) and data["audio_base64"]:
            audio_b64 = data["audio_base64"]
        elif isinstance(data.get("audio"), str) and data["audio"]:
            audio_b64 = data["audio"]
        elif isinstance(data.get("audios"), list) and data["audios"]:
            first = data["audios"][0]
            if isinstance(first, str) and first:
                audio_b64 = first
        return audio_b64, mime_type, latency_ms
    except Exception as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        logger.warning("Content Studio synthesize_cloned_voice failed: %s", exc)
        return None, "audio/wav", latency_ms
