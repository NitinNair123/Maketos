"""Voice Router: Enforces Customer's Pinned Voice + Credit Safety Caps + Seamless Fallback."""

import logging
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.models.domain import PinnedVoiceProfile
from app.models.entities import CreditUsageLedger
from app.voice.base import STTResult, TTSResult
from app.voice.elevenlabs_provider import ElevenLabsTTSProvider
from app.voice.fallback_provider import BrowserFallbackTTSProvider, GroqWhisperSTTProvider
from app.voice.sarvam_provider import SarvamVoiceProvider


logger = logging.getLogger(__name__)
sarvam_provider = SarvamVoiceProvider()
elevenlabs_provider = ElevenLabsTTSProvider()
groq_stt_provider = GroqWhisperSTTProvider()
browser_tts_provider = BrowserFallbackTTSProvider()


async def get_provider_used_chars(db: AsyncSession, provider: str) -> int:
    stmt = select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
        CreditUsageLedger.provider == provider,
        CreditUsageLedger.unit_type == "characters",
    )
    res = await db.execute(stmt)
    return int(res.scalar_one() or 0)


async def log_credit_usage(
    db: AsyncSession,
    provider: str,
    unit_type: str,
    units_used: int,
    session_id: str | None = None,
) -> None:
    if units_used <= 0:
        return
    db.add(
        CreditUsageLedger(
            provider=provider,
            unit_type=unit_type,
            units_used=units_used,
            session_id=session_id,
        )
    )


async def transcribe_trainee_audio(
    db: AsyncSession,
    audio_bytes: bytes,
    filename: str,
    language_hint: str,
    session_id: str | None = None,
) -> STTResult:
    # Prefer Sarvam Saarika for Hinglish if key exists, else Groq Whisper Free, else reverse order for English
    order = ["sarvam", "groq"] if language_hint == "hinglish" else ["groq", "sarvam"]
    for cand in order:
        if cand == "sarvam" and settings.sarvam_api_key.strip():
            try:
                res = await sarvam_provider.transcribe(audio_bytes, filename, language_hint)
                await log_credit_usage(db, "sarvam", "stt_requests", 1, session_id)
                return res
            except Exception as exc:
                logger.warning("Sarvam STT failed: %s", exc)
                continue
        if cand == "groq" and settings.groq_api_key.strip():
            try:
                res = await groq_stt_provider.transcribe(audio_bytes, filename, language_hint)
                await log_credit_usage(db, "groq", "stt_requests", 1, session_id)
                return res
            except Exception as exc:
                logger.warning("Groq Whisper STT failed: %s", exc)
                continue

    raise RuntimeError(
        "No server STT API key configured (SARVAM_API_KEY or GROQ_API_KEY). "
        "Use Browser Speech Recognition mode or enter an API key in .env."
    )


async def synthesize_pinned_customer_voice(
    db: AsyncSession,
    text: str,
    pinned_voice: PinnedVoiceProfile,
    emotion: str,
    session_id: str | None = None,
    silent_dev_override: bool = False,
) -> TTSResult:
    """Strictly uses the customer's pinned voice unless silent_dev is toggled or free-credit cap is reached."""
    if silent_dev_override or pinned_voice.provider == "browser_fallback":
        return await browser_tts_provider.synthesize(text, pinned_voice.voice_id, pinned_voice.language_code, emotion)

    if pinned_voice.provider == "sarvam" and settings.sarvam_api_key.strip():
        used = await get_provider_used_chars(db, "sarvam")
        if used + len(text) <= settings.sarvam_char_budget_limit:
            try:
                res = await sarvam_provider.synthesize(text, pinned_voice.voice_id, pinned_voice.language_code, emotion)
                await log_credit_usage(db, "sarvam", "characters", res.characters_billed, session_id)
                return res
            except Exception as exc:
                logger.warning("Sarvam TTS failed (voice=%s): %s", pinned_voice.voice_id, exc)

    if pinned_voice.provider == "elevenlabs" and settings.elevenlabs_api_key.strip():
        used = await get_provider_used_chars(db, "elevenlabs")
        if used + len(text) <= settings.elevenlabs_char_budget_limit:
            try:
                res = await elevenlabs_provider.synthesize(
                    text, pinned_voice.voice_id, pinned_voice.language_code, emotion
                )
                await log_credit_usage(db, "elevenlabs", "characters", res.characters_billed, session_id)
                return res
            except Exception as exc:
                logger.warning("ElevenLabs TTS failed (voice=%s): %s", pinned_voice.voice_id, exc)

    # Safe zero-crash degradation if free-credit cap reached or network failed
    return await browser_tts_provider.synthesize(text, pinned_voice.voice_id, pinned_voice.language_code, emotion)
