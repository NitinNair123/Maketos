"""Switchable AI Provider Routes (Route A: Native WebRTC Live/Duplex + Route B: Fastest Cheapest) for PitchCraft 3.0 Lab.

Exposes clear, non-secret status metadata so the active route and live
runtime components are always unmistakable across Studio, Live Call, and Debrief UIs.
"""

from typing import Literal
from app.config import settings

ProviderModeKey = Literal[
    "gemini_live_webrtc",
    "gemini_duplex_webrtc",
    "gemini_all",
    "hybrid_cf_gemini",
    "gemini_sarvam_voice",
    "legacy",
]

LAB_PROVIDER_MODE_ORDER: tuple[ProviderModeKey, ...] = (
    "gemini_live_webrtc",
    "gemini_duplex_webrtc",
    "gemini_sarvam_voice",
    "hybrid_cf_gemini",
)

_MODE_SPECS: dict[ProviderModeKey, dict] = {
    "gemini_live_webrtc": {
        "option_number": "A1",
        "route_group": "Route A · Best Human Voice (Native WebRTC)",
        "badge": "ROUTE A · GEMINI LIVE 1 (WEBRTC)",
        "label": "Route A · Gemini Live 1 (Native WebRTC)",
        "tagline": "Sub-second human speech-to-speech over WebRTC · 70+ languages & Hinglish · instant barge-in ($0 Free Tier).",
        "accent": "sky",
        "transport": "webrtc",
        "live_model_attr": "gemini_live_model",
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["gemini", "cloudflare", "sarvam", "groq"],
        "tts_primary": "gemini_live",
    },
    "gemini_duplex_webrtc": {
        "option_number": "A2",
        "route_group": "Route A · Best Human Voice (Native WebRTC)",
        "badge": "ROUTE A+ · DUPLEX 1 (OVERLAPPING)",
        "label": "Route A+ · Gemini Live Duplex 1 (Full-Duplex)",
        "tagline": "True full-duplex overlapping WebRTC with natural backchannels while you talk (English-optimized, $0 Free Tier).",
        "accent": "violet",
        "transport": "webrtc",
        "live_model_attr": "gemini_duplex_model",
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["gemini", "cloudflare", "sarvam", "groq"],
        "tts_primary": "gemini_live",
    },
    "gemini_sarvam_voice": {
        "option_number": "B1",
        "route_group": "Route B · Best Cheapest ($0 Brain + High Volume)",
        "badge": "ROUTE B · CHEAPEST INDIAN VOICE",
        "label": "Route B · Fastest Cheapest (Gemini 3.1 Lite + Sarvam)",
        "tagline": "676ms Gemini 3.1 Flash-Lite brain ($0) + ~606ms regional Indian Sarvam voice & STT.",
        "accent": "amber",
        "transport": "cascaded",
        "live_model_attr": None,
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["sarvam", "cloudflare", "groq", "gemini"],
        "tts_primary": "sarvam",
    },
    "hybrid_cf_gemini": {
        "option_number": "B2",
        "route_group": "Route B · Best Cheapest ($0 Brain + High Volume)",
        "badge": "ROUTE B+ · $0 HIGH-VOLUME HYBRID",
        "label": "Route B+ · $0 High-Volume (Gemini + CF/Groq Whisper)",
        "tagline": "676ms Gemini 3.1 Lite + Cloudflare Whisper (214 free min/day; auto-fallback to Gemini STT) + Gemini/Browser TTS.",
        "accent": "emerald",
        "transport": "cascaded",
        "live_model_attr": None,
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["cloudflare", "groq", "gemini", "sarvam"],
        "tts_primary": "gemini",
    },
    "gemini_all": {
        "option_number": "01",
        "route_group": "Cascaded All-Gemini",
        "badge": "CASCADED · ALL-GEMINI",
        "label": "Cascaded All-Gemini (REST)",
        "tagline": "Single-key cascaded Gemini REST stack for Brain, STT, and TTS.",
        "accent": "sky",
        "transport": "cascaded",
        "live_model_attr": None,
        "llm_order": ["gemini", "sarvam", "groq"],
        "stt_order": ["gemini", "cloudflare", "sarvam", "groq"],
        "tts_primary": "gemini",
    },
    "legacy": {
        "option_number": "00",
        "route_group": "Default",
        "badge": "STANDARD",
        "label": "Default Stack",
        "tagline": "Uses the server default LLM and voice routing.",
        "accent": "slate",
        "transport": "cascaded",
        "live_model_attr": None,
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

    live_model_attr = spec.get("live_model_attr")
    live_model = getattr(settings, live_model_attr, None) if live_model_attr else None

    if key in ("gemini_live_webrtc", "gemini_duplex_webrtc"):
        gemini_ok = _has_gemini()
        if not gemini_ok:
            _add_missing("GEMINI_API_KEY")
        prov_tag = "gemini_duplex" if key == "gemini_duplex_webrtc" else "gemini_live"
        model_name = live_model or (
            settings.gemini_duplex_model if key == "gemini_duplex_webrtc" else settings.gemini_live_model
        )
        brain = {"provider": prov_tag, "model": model_name, "configured": gemini_ok}
        stt = {"provider": "webrtc_native", "model": f"{model_name} (WebRTC Audio-In)", "configured": gemini_ok}
        tts = {"provider": "webrtc_native", "model": f"Fola · {model_name} (WebRTC Audio-Out)", "configured": gemini_ok}
    elif key == "gemini_all":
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
        "route_group": spec["route_group"],
        "badge": spec["badge"],
        "label": spec["label"],
        "tagline": spec["tagline"],
        "accent": spec["accent"],
        "transport": spec["transport"],
        "live_model": live_model,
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
