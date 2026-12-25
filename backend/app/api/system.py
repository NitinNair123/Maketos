"""System Status, Free-Credit Usage Meter & DPDP Recording Consent Endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import get_current_user, get_user_daily_usage, is_admin_user, serialize_user_profile
from app.config import settings
from app.database import get_db
from app.engines.languages import list_supported_languages_public
from app.engines.skill_progression import compute_skill_summary
from app.models.entities import CreditUsageLedger, SessionTurn, User
from app.voice.router import get_provider_used_chars

router = APIRouter(prefix="/api/system", tags=["system"])


class ConsentUpdateRequest(BaseModel):
    voice_recording_consent: bool


@router.get("/status")
async def get_system_and_credit_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = current_user
    full_access = is_admin_user(user)
    usage = await get_user_daily_usage(db, user)

    if full_access:
        sarvam_used = await get_provider_used_chars(db, "sarvam")
        eleven_used = await get_provider_used_chars(db, "elevenlabs")
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        llm_stmt = select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
            CreditUsageLedger.unit_type == "turns",
            CreditUsageLedger.created_at >= today_start,
        )
        llm_turns = int((await db.execute(llm_stmt)).scalar_one() or 0)
        sarvam_limit = settings.sarvam_char_budget_limit
        eleven_limit = settings.elevenlabs_char_budget_limit
        llm_turn_limit = settings.daily_llm_turn_limit
    else:
        # Limited users only see their own quota consumption, never global server totals
        sarvam_used = usage["tts_chars_today"]
        sarvam_limit = user.daily_tts_char_limit if user.daily_tts_char_limit is not None else settings.limited_daily_tts_char_limit
        eleven_used = 0
        eleven_limit = 0
        llm_turns = usage["turns_today"]
        llm_turn_limit = user.daily_turn_limit if user.daily_turn_limit is not None else settings.limited_daily_turn_limit

    stt_stmt = select(func.avg(SessionTurn.stt_latency_ms)).where(
        SessionTurn.speaker == "trainee",
        SessionTurn.stt_latency_ms > 0,
    )
    avg_stt_ms = (await db.execute(stt_stmt)).scalar_one()

    lat_stmt = select(
        func.avg(SessionTurn.llm_latency_ms),
        func.avg(SessionTurn.tts_latency_ms),
    ).where(SessionTurn.speaker == "customer")
    avg_row = (await db.execute(lat_stmt)).one()

    skill_summary = await compute_skill_summary(db, user.id)
    profile = serialize_user_profile(user, usage)

    return {
        "learner": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
            "access_tier": user.access_tier,
            "mode": "full_api_access" if full_access else "limited_access",
            "voice_recording_consent": user.voice_recording_consent,
        },
        "account": profile,
        "providers_configured": {
            "sarvam_voice": bool(settings.sarvam_api_key.strip()) and profile["permissions"]["can_use_voice_api"],
            "sarvam_llm": bool(settings.sarvam_api_key.strip()),
            "elevenlabs_voice": bool(settings.elevenlabs_api_key.strip()) and profile["permissions"]["can_use_elevenlabs"],
            "gemini_llm": bool(settings.gemini_api_key.strip()),
            "groq_llm_and_whisper": bool(settings.groq_api_key.strip()),
            "default_voice_strategy": settings.default_voice_strategy,
            "llm_primary_provider": settings.llm_primary_provider,
        },
        "sarvam_models": {
            "llm": settings.sarvam_llm_model,
            "prism": settings.sarvam_prism_model,
            "token_factory": settings.sarvam_token_factory_model,
            "stt": settings.sarvam_stt_model,
            "tts": settings.sarvam_tts_model,
            "tts_beta_active": bool((settings.sarvam_tts_beta_model or "").strip()),
            "translate": settings.sarvam_translate_model,
            "doc_ai": "doc-ai/v1",
        },
        "supported_languages": list_supported_languages_public(),
        "skill_summary": skill_summary,
        "credits_meter": {
            "sarvam_chars_used": sarvam_used,
            "sarvam_chars_limit": sarvam_limit,
            "elevenlabs_chars_used": eleven_used,
            "elevenlabs_chars_limit": eleven_limit,
            "llm_turns_used": llm_turns,
            "daily_llm_turn_limit": llm_turn_limit,
            "elevenlabs_license_note": "Free tier is for non-commercial testing; upgrade before charging users.",
        },
        "avg_latency_ms": {
            "stt_ms": round(float(avg_stt_ms or 0)),
            "llm_ms": round(float(avg_row[0] or 0)),
            "tts_ms": round(float(avg_row[1] or 0)),
        },
    }


@router.post("/consent")
async def update_recording_consent(
    body: ConsentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    current_user.voice_recording_consent = body.voice_recording_consent
    await db.commit()
    return {"voice_recording_consent": current_user.voice_recording_consent}
