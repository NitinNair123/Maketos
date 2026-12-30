"""Switchable AI Provider Modes for PitchCraft 3.0 Lab.

Supports side-by-side testing of all 3 free-tier / hybrid stacks while
exposing clear, non-secret status metadata so the active mode is always
unmistakable in Studio, Live Call, and Debrief UIs.
"""

from typing import Literal
from app.config import settings

ProviderModeKey = Literal[
    "gemini_all",
    "hybrid_cf_gemini",
    "gemini_sarvam_voice",
    "legacy",
]

LAB_PROVIDER_MODE_ORDER: tuple[ProviderModeKey, ...] = (
    "gemini_all",
    "hybrid_cf_gemini",
    "gemini_sarvam_voice",
)

_MODE_SPECS: dict[ProviderModeKey, dict] = {
    "gemini_all": {
        "option_number": "01",
        "badge": "MODE 1 · ALL-GEMINI",
        "label": "All-Gemini Free Tier",
        "tagline": "Single-key stack using Gemini for reasoning, STT, and TTS.",
        "accent": "sky",
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["gemini", "cloudflare", "sarvam", "groq"],
        "tts_primary": "gemini",
    },
    "hybrid_cf_gemini": {
        "option_number": "02",
        "badge": "MODE 2 · HYBRID FREE",
        "label": "Hybrid Free (Gemini + CF Whisper)",
        "tagline": "High-volume free STT (~214 min/day) with Gemini brain & TTS.",
        "accent": "emerald",
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["cloudflare", "gemini", "sarvam", "groq"],
        "tts_primary": "gemini",
    },
    "gemini_sarvam_voice": {
        "option_number": "03",
        "badge": "MODE 3 · GEMINI + SARVAM",
        "label": "Gemini Brain + Sarvam Voice",
        "tagline": "Gemini reasoning with regional Indian Sarvam voice & STT.",
        "accent": "amber",
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["sarvam", "cloudflare", "gemini", "groq"],
        "tts_primary": "sarvam",
    },
    "legacy": {
        "option_number": "00",
        "badge": "STANDARD",
        "label": "Default Stack",
        "tagline": "Uses the server default LLM and voice routing.",
        "accent": "slate",
        "llm_order": None,
        "stt_order": ["sarvam", "groq"],
        "tts_primary": None,
    },
}


def normalize_provider_mode(mode: str | None) -> ProviderModeKey:
    raw = (mode or "").strip().lower()
    if raw in _MODE_SPECS:
        return raw  # type: ignore[return-value]
    default_raw = (settings.default_provider_mode or "legacy").strip().lower()
    if default_raw in _MODE_SPECS:
        return default_raw  # type: ignore[return-value]
    return "legacy"


def get_llm_order(mode: str | None) -> list[str] | None:
    key = normalize_provider_mode(mode)
    order = _MODE_SPECS[key]["llm_order"]
    return list(order) if order is not None else None


def get_stt_order(mode: str | None) -> list[str]:
    key = normalize_provider_mode(mode)
    return list(_MODE_SPECS[key]["stt_order"])


def get_tts_strategy(mode: str | None, requested_voice_strategy: str | None) -> str | None:
    if (requested_voice_strategy or "").strip().lower() == "silent_dev":
        return "silent_dev"
    key = normalize_provider_mode(mode)
    primary = _MODE_SPECS[key]["tts_primary"]
    if primary:
        return str(primary)
    return requested_voice_strategy


def _has_gemini() -> bool:
    return bool(settings.gemini_api_key.strip())


def _has_cloudflare() -> bool:
    return bool(settings.cloudflare_account_id.strip() and settings.cloudflare_api_token.strip())


def _has_sarvam() -> bool:
    return bool(settings.sarvam_api_key.strip())


def _has_groq() -> bool:
    return bool(settings.groq_api_key.strip())


def describe_provider_mode(mode: str | None) -> dict:
    key = normalize_provider_mode(mode)
    spec = _MODE_SPECS[key]

    missing_keys: list[str] = []

    def _add_missing(*names: str) -> None:
        for n in names:
            if n not in missing_keys:
                missing_keys.append(n)

    if key == "gemini_all":
        gemini_ok = _has_gemini()
        if not gemini_ok:
            _add_missing("GEMINI_API_KEY")
        brain = {"provider": "gemini", "model": settings.gemini_model, "configured": gemini_ok}
        stt = {"provider": "gemini", "model": settings.gemini_stt_model, "configured": gemini_ok}
        tts = {"provider": "gemini", "model": settings.gemini_tts_model, "configured": gemini_ok}
    elif key == "hybrid_cf_gemini":
        gemini_ok = _has_gemini()
        cf_ok = _has_cloudflare()
        if not gemini_ok:
            _add_missing("GEMINI_API_KEY")
        if not settings.cloudflare_account_id.strip():
            _add_missing("CLOUDFLARE_ACCOUNT_ID")
        if not settings.cloudflare_api_token.strip():
            _add_missing("CLOUDFLARE_API_TOKEN")
        brain = {"provider": "gemini", "model": settings.gemini_model, "configured": gemini_ok}
        stt = {"provider": "cloudflare", "model": settings.cloudflare_whisper_model, "configured": cf_ok}
        tts = {"provider": "gemini", "model": settings.gemini_tts_model, "configured": gemini_ok}
    elif key == "gemini_sarvam_voice":
        gemini_ok = _has_gemini()
        sarvam_ok = _has_sarvam()
        if not gemini_ok:
            _add_missing("GEMINI_API_KEY")
        if not sarvam_ok:
            _add_missing("SARVAM_API_KEY")
        brain = {"provider": "gemini", "model": settings.gemini_model, "configured": gemini_ok}
        stt = {"provider": "sarvam", "model": settings.sarvam_stt_model, "configured": sarvam_ok}
        tts = {"provider": "sarvam", "model": settings.sarvam_tts_model, "configured": sarvam_ok}
    else:
        primary_llm = (settings.llm_primary_provider or "sarvam").strip().lower()
        llm_ok = (
            _has_sarvam()
            if primary_llm == "sarvam"
            else _has_gemini()
            if primary_llm == "gemini"
            else _has_groq()
        )
        llm_model = (
            settings.sarvam_llm_model
            if primary_llm == "sarvam"
            else settings.gemini_model
            if primary_llm == "gemini"
            else settings.groq_model
        )
        voice_primary = (settings.default_voice_strategy or "sarvam").strip().lower()
        stt_ok = _has_sarvam() or _has_groq()
        tts_ok = _has_sarvam() if voice_primary == "sarvam" else voice_primary == "silent_dev"
        brain = {"provider": primary_llm, "model": llm_model, "configured": llm_ok}
        stt = {
            "provider": "sarvam" if _has_sarvam() else ("groq" if _has_groq() else "browser"),
            "model": settings.sarvam_stt_model if _has_sarvam() else "whisper-large-v3-turbo",
            "configured": stt_ok,
        }
        tts = {
            "provider": voice_primary,
            "model": settings.sarvam_tts_model if voice_primary == "sarvam" else voice_primary,
            "configured": tts_ok,
        }
        if not llm_ok:
            _add_missing(f"{primary_llm.upper()}_API_KEY")

    ready = bool(brain["configured"] and stt["configured"] and tts["configured"])
    return {
        "id": key,
        "option_number": spec["option_number"],
        "badge": spec["badge"],
        "label": spec["label"],
        "tagline": spec["tagline"],
        "accent": spec["accent"],
        "ready": ready,
        "missing_keys": missing_keys,
        "components": {
            "brain": brain,
            "stt": stt,
            "tts": tts,
        },
    }


def list_provider_modes() -> list[dict]:
    return [describe_provider_mode(mode) for mode in LAB_PROVIDER_MODE_ORDER]
