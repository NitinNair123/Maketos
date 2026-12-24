"""System Status, Free-Credit Usage Meter & DPDP Recording Consent Endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.database import get_db
from app.engines.languages import list_supported_languages_public
from app.engines.skill_progression import compute_skill_summary
from app.models.entities import CreditUsageLedger, SessionTurn, User
from app.voice.router import get_provider_used_chars

router = APIRouter(prefix="/api/system", tags=["system"])


async def get_or_create_solo_learner(db: AsyncSession) -> User:
    res = await db.execute(select(User).limit(1))
    user = res.scalar_one_or_none()
    if not user:
        user = User(display_name="Solo Learner", org_id=None, role="learner")
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user


class ConsentUpdateRequest(BaseModel):
    voice_recording_consent: bool


@router.get("/status")
async def get_system_and_credit_status(db: AsyncSession = Depends(get_db)) -> dict:
    user = await get_or_create_solo_learner(db)
    sarvam_used = await get_provider_used_chars(db, "sarvam")
    eleven_used = await get_provider_used_chars(db, "elevenlabs")

    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    llm_stmt = select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
        CreditUsageLedger.unit_type == "turns",
        CreditUsageLedger.created_at >= today_start,
    )
    llm_turns = int((await db.execute(llm_stmt)).scalar_one() or 0)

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

    return {
        "learner": {
            "id": user.id,
            "display_name": user.display_name,
            "mode": "individual_self_serve",
            "voice_recording_consent": user.voice_recording_consent,
        },
        "providers_configured": {
            "sarvam_voice": bool(settings.sarvam_api_key.strip()),
            "sarvam_llm": bool(settings.sarvam_api_key.strip()),
            "elevenlabs_voice": bool(settings.elevenlabs_api_key.strip()),
            "gemini_llm": bool(settings.gemini_api_key.strip()),
            "groq_llm_and_whisper": bool(settings.groq_api_key.strip()),
            "default_voice_strategy": settings.default_voice_strategy,
            "llm_primary_provider": settings.llm_primary_provider,
        },
        "sarvam_models": {
            "llm": settings.sarvam_llm_model,
            "stt": settings.sarvam_stt_model,
            "tts": settings.sarvam_tts_model,
            "tts_beta_active": bool((settings.sarvam_tts_beta_model or "").strip()),
            "translate": settings.sarvam_translate_model,
        },
        "supported_languages": list_supported_languages_public(),
        "skill_summary": skill_summary,
        "credits_meter": {
            "sarvam_chars_used": sarvam_used,
            "sarvam_chars_limit": settings.sarvam_char_budget_limit,
            "elevenlabs_chars_used": eleven_used,
            "elevenlabs_chars_limit": settings.elevenlabs_char_budget_limit,
            "llm_turns_used": llm_turns,
            "daily_llm_turn_limit": settings.daily_llm_turn_limit,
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
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await get_or_create_solo_learner(db)
    user.voice_recording_consent = body.voice_recording_consent
    await db.commit()
    return {"voice_recording_consent": user.voice_recording_consent}
