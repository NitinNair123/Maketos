"""Voice Router: Enforces Customer's Pinned Voice + Credit Safety Caps + Seamless Fallback."""

import asyncio
import logging
from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.models.domain import PinnedVoiceProfile
from app.models.entities import CreditUsageLedger
from app.providers_modes import get_stt_order
from app.voice.base import STTResult, TTSResult
from app.voice.cloudflare_provider import CloudflareWhisperSTTProvider
from app.voice.elevenlabs_provider import ElevenLabsTTSProvider
from app.voice.fallback_provider import BrowserFallbackTTSProvider, GroqWhisperSTTProvider
from app.voice.gemini_provider import GeminiSTTProvider, GeminiTTSProvider
from app.voice.sarvam_provider import SarvamVoiceProvider


logger = logging.getLogger(__name__)
sarvam_provider = SarvamVoiceProvider()
elevenlabs_provider = ElevenLabsTTSProvider()
groq_stt_provider = GroqWhisperSTTProvider()
gemini_stt_provider = GeminiSTTProvider()
gemini_tts_provider = GeminiTTSProvider()
cloudflare_stt_provider = CloudflareWhisperSTTProvider()
browser_tts_provider = BrowserFallbackTTSProvider()


async def get_provider_used_chars(db: AsyncSession, provider: str) -> int:
    stmt = select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
        CreditUsageLedger.provider == provider,
        CreditUsageLedger.unit_type == "characters",
    )
    res = await db.execute(stmt)
    return int(res.scalar_one() or 0)


async def get_user_daily_tts_chars(db: AsyncSession, user_id: str) -> int:
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    stmt = select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
        CreditUsageLedger.user_id == user_id,
        CreditUsageLedger.unit_type == "characters",
        CreditUsageLedger.created_at >= today_start,
    )
    res = await db.execute(stmt)
    return int(res.scalar_one() or 0)


async def log_credit_usage(
    db: AsyncSession,
    provider: str,
    unit_type: str,
    units_used: int,
    session_id: str | None = None,
    user_id: str | None = None,
) -> None:
    if units_used <= 0:
        return
    db.add(
        CreditUsageLedger(
            user_id=user_id,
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
    keyterms: list[str] | None = None,
    user_id: str | None = None,
    provider_mode: str | None = None,
) -> STTResult:
    order = get_stt_order(provider_mode)
    any_configured = False
    last_error: str | None = None
    for cand in order:
        if cand == "cloudflare" and settings.cloudflare_account_id.strip() and settings.cloudflare_api_token.strip():
            any_configured = True
            try:
                res = await cloudflare_stt_provider.transcribe(audio_bytes, filename, language_hint)
                await log_credit_usage(db, "cloudflare", "stt_requests", 1, session_id, user_id=user_id)
                return res
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = f"Cloudflare Whisper STT: {exc}"
                logger.warning("Cloudflare Whisper STT failed: %s", exc)
                continue
        if cand == "gemini" and settings.gemini_api_key.strip():
            any_configured = True
            try:
                res = await gemini_stt_provider.transcribe(audio_bytes, filename, language_hint)
                await log_credit_usage(db, "gemini", "stt_requests", 1, session_id, user_id=user_id)
                return res
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = f"Gemini STT: {exc}"
                logger.warning("Gemini STT failed: %s", exc)
                continue
        if cand == "sarvam" and settings.sarvam_api_key.strip():
            any_configured = True
            try:
                res = await sarvam_provider.transcribe(audio_bytes, filename, language_hint, keyterms=keyterms)
                await log_credit_usage(db, "sarvam", "stt_requests", 1, session_id, user_id=user_id)
                return res
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = f"Sarvam STT: {exc}"
                logger.warning("Sarvam STT failed: %s", exc)
                continue
        if cand == "groq" and settings.groq_api_key.strip():
            any_configured = True
            try:
                res = await groq_stt_provider.transcribe(audio_bytes, filename, language_hint)
                await log_credit_usage(db, "groq", "stt_requests", 1, session_id, user_id=user_id)
                return res
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = f"Groq Whisper STT: {exc}"
                logger.warning("Groq Whisper STT failed: %s", exc)
                continue

    if any_configured:
        raise RuntimeError(
            f"Voice transcription failed ({last_error or 'upstream error'}). "
            "Please speak clearly for at least 1 second and try again."
        )

    raise RuntimeError(
        "No server STT API key configured (GEMINI_API_KEY, CLOUDFLARE_ACCOUNT_ID/TOKEN, SARVAM_API_KEY, or GROQ_API_KEY). "
        "Use Browser Speech Recognition mode or enter an API key in .env."
    )


async def translate_for_learner(
    db: AsyncSession,
    text: str,
    target_language_code: str,
    source_language_code: str = "auto",
    session_id: str | None = None,
    user_id: str | None = None,
) -> str:
    """Translate coaching/debrief text via Sarvam Mayura v1 and log character usage."""
    if not text or not text.strip():
        return ""
    if not settings.sarvam_api_key.strip():
        raise RuntimeError("SARVAM_API_KEY is not configured for Mayura translation.")
    translated, billed = await sarvam_provider.translate(
        text=text,
        target_language_code=target_language_code,
        source_language_code=source_language_code,
    )
    await log_credit_usage(db, "sarvam", "translate_chars", billed, session_id, user_id=user_id)
    return translated


async def synthesize_pinned_customer_voice(
    db: AsyncSession | None,
    text: str,
    pinned_voice: PinnedVoiceProfile,
    emotion: str,
    session_id: str | None = None,
    silent_dev_override: bool = False,
    user_id: str | None = None,
    user_tts_char_limit: int | None = None,
    allow_elevenlabs: bool = True,
    tts_mode: str = "quality",
    allow_sound_tags: bool = True,
    skip_credit_log: bool = False,
    precomputed_user_tts_chars: int | None = None,
    precomputed_provider_chars: int | None = None,
    stream_voice=None,
) -> TTSResult:
    """Strictly uses the customer's pinned voice unless silent_dev is toggled or free-credit/user cap is reached."""
    if silent_dev_override or pinned_voice.provider == "browser_fallback":
        return await browser_tts_provider.synthesize(text, pinned_voice.voice_id, pinned_voice.language_code, emotion)

    if pinned_voice.provider == "gemini_live":
        return TTSResult(
            audio_base64=None,
            mime_type="audio/webrtc",
            provider="gemini_live_webrtc",
            voice_id=pinned_voice.voice_id or "Fola",
            characters_billed=0,
            latency_ms=0,
            use_browser_speech_fallback=False,
        )

    if user_id and user_tts_char_limit is not None:
        if precomputed_user_tts_chars is not None:
            used_by_user = precomputed_user_tts_chars
        else:
            if db is None:
                raise ValueError("db is required when precomputed_user_tts_chars is None")
            used_by_user = await get_user_daily_tts_chars(db, user_id)
        if used_by_user + len(text) > user_tts_char_limit:
            logger.info("User %s reached daily TTS char cap (%s); degrading to browser TTS.", user_id, user_tts_char_limit)
            return await browser_tts_provider.synthesize(text, pinned_voice.voice_id, pinned_voice.language_code, emotion)

    if pinned_voice.provider == "gemini" and settings.gemini_api_key.strip():
        try:
            res = await gemini_tts_provider.synthesize(
                text,
                pinned_voice.voice_id,
                pinned_voice.language_code,
                emotion,
            )
            if not skip_credit_log and db is not None:
                await log_credit_usage(db, "gemini", "characters", res.characters_billed, session_id, user_id=user_id)
            return res
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Gemini TTS failed (voice=%s): %s", pinned_voice.voice_id, exc)

    if pinned_voice.provider == "sarvam" and settings.sarvam_api_key.strip():
        if precomputed_provider_chars is not None:
            used = precomputed_provider_chars
        else:
            if db is None:
                raise ValueError("db is required when precomputed_provider_chars is None")
            used = await get_provider_used_chars(db, "sarvam")
        if used + len(text) <= settings.sarvam_char_budget_limit:
            if pinned_voice.voice_id.startswith("svc-"):
                try:
                    from app.engines.content_studio import synthesize_cloned_voice

                    audio_b64, mime_type, latency_ms = await synthesize_cloned_voice(
                        text, pinned_voice.voice_id, pinned_voice.language_code
                    )
                    if audio_b64:
                        res = TTSResult(
                            audio_base64=audio_b64,
                            mime_type=mime_type or "audio/wav",
                            provider="sarvam",
                            voice_id=pinned_voice.voice_id,
                            characters_billed=len(text),
                            latency_ms=latency_ms,
                            use_browser_speech_fallback=False,
                        )
                        if not skip_credit_log and db is not None:
                            await log_credit_usage(db, "sarvam", "characters", res.characters_billed, session_id, user_id=user_id)
                        return res
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Cloned voice TTS failed (voice=%s); falling back to Bulbul: %s", pinned_voice.voice_id, exc)
            if stream_voice and not pinned_voice.voice_id.startswith("svc-"):
                streamed = await stream_voice(text, pinned_voice, emotion)
                if streamed is not None:
                    return streamed
            try:
                res = await sarvam_provider.synthesize(
                    text,
                    pinned_voice.voice_id,
                    pinned_voice.language_code,
                    emotion,
                    tts_mode=tts_mode,
                    allow_sound_tags=allow_sound_tags,
                )
                if not skip_credit_log and db is not None:
                    await log_credit_usage(db, "sarvam", "characters", res.characters_billed, session_id, user_id=user_id)
                return res
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Sarvam TTS failed (voice=%s): %s", pinned_voice.voice_id, exc)

    if allow_elevenlabs and pinned_voice.provider == "elevenlabs" and settings.elevenlabs_api_key.strip():
        if precomputed_provider_chars is not None:
            used = precomputed_provider_chars
        else:
            if db is None:
                raise ValueError("db is required when precomputed_provider_chars is None")
            used = await get_provider_used_chars(db, "elevenlabs")
        if used + len(text) <= settings.elevenlabs_char_budget_limit:
            try:
                res = await elevenlabs_provider.synthesize(
                    text, pinned_voice.voice_id, pinned_voice.language_code, emotion
                )
                if not skip_credit_log and db is not None:
                    await log_credit_usage(db, "elevenlabs", "characters", res.characters_billed, session_id, user_id=user_id)
                return res
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("ElevenLabs TTS failed (voice=%s): %s", pinned_voice.voice_id, exc)

    # Safe zero-crash degradation if free-credit cap reached or network failed
    return await browser_tts_provider.synthesize(text, pinned_voice.voice_id, pinned_voice.language_code, emotion)
