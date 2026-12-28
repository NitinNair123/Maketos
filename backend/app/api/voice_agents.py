"""Sarvam Voice Agents (Samvaad) Blueprint, Webhook Tools & Session Dispatch API."""

from __future__ import annotations

import json
from urllib.parse import urlsplit
import httpx
from fastapi.responses import JSONResponse
from app.http_pool import get_shared_http_client
from app.security import SlidingWindowRateLimiter
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, is_admin_user, coaching_granted, enforce_turn_quota
from app.config import settings
from app.database import get_db
from app.engines.samvaad_agent import (
    build_coach_briefing_script,
    build_samvaad_agent_blueprint,
    dispatch_samvaad_agent_session,
    verify_samvaad_signature,
)
from app.engines.skill_progression import compute_skill_summary
from app.models.domain import PinnedVoiceProfile
from app.models.entities import CoachingDebrief, Customer, Product, SimulationSession, User
from app.voice.router import log_credit_usage, synthesize_pinned_customer_voice

router = APIRouter(prefix="/api/voice-agents", tags=["voice-agents"])
_widget_limit = SlidingWindowRateLimiter(max_events=3, window_seconds=60)


@router.post("/widget/session")
async def widget_session(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Sign one browser call for the configured agent only. No telephony permissions."""
    if not coaching_granted(current_user) or (current_user.access_tier != "full" and not settings.limited_allow_voice_api):
        raise HTTPException(403, "Private coaching access is required.")
    key = settings.sarvam_widget_api_key.strip()
    org = settings.sarvam_voice_agent_org_id
    workspace = settings.sarvam_voice_agent_workspace_id
    agent = settings.sarvam_voice_agent_id
    version = settings.sarvam_widget_version
    if not settings.widget_configured:
        raise HTTPException(503, "Voice coaching is not configured yet.")
    await enforce_turn_quota(db, current_user)
    _widget_limit.hit_or_raise(current_user.id)
    endpoint = (f"https://apps.sarvam.ai/api/app-runtime/orgs/{org}/workspaces/"
                f"{workspace}/apps/{agent}/url")
    try:
        response = await get_shared_http_client().get(
            endpoint, headers={"X-API-Key": key}, params={"version": version, "interaction_type": "call"},
            timeout=12, follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        url = urlsplit(data["url"])
        if (url.scheme != "wss" or not (url.hostname or "").endswith(".sarvam.ai")
                or not isinstance(data["reference_id"], str) or not data["reference_id"]):
            raise ValueError("Invalid voice session")
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(502, "Sarvam could not open a voice session. Please try again.") from None
    await log_credit_usage(db, "sarvam", "turns", 1, user_id=current_user.id)
    await db.commit()
    return JSONResponse({"url": data["url"], "reference_id": data["reference_id"]},
                        headers={"Cache-Control": "no-store, private"})


class DispatchAgentRequest(BaseModel):
    target: str = Field(default="web_coach", min_length=1, max_length=120)
    agent_id: str | None = Field(default=None, max_length=120)
    language_code: str = Field(default="hi-IN", max_length=16)


class CoachBriefingRequest(BaseModel):
    language_code: str = Field(default="hinglish", max_length=24)
    silent_dev: bool = Field(default=False)
    session_id: str | None = Field(default=None, max_length=120)
    tts_mode: str = Field(default="fast", max_length=16)


_LANG_TO_BCP47 = {
    "hinglish": "hi-IN",
    "hindi": "hi-IN",
    "english": "en-IN",
    "tamil": "ta-IN",
    "telugu": "te-IN",
    "kannada": "kn-IN",
    "bengali": "bn-IN",
    "marathi": "mr-IN",
    "gujarati": "gu-IN",
    "malayalam": "ml-IN",
    "punjabi": "pa-IN",
    "odia": "od-IN",
}


def _resolve_bcp47(lang: str) -> str:
    clean = (lang or "").strip()
    if "-" in clean and len(clean) >= 4:
        return clean
    return _LANG_TO_BCP47.get(clean.lower(), "hi-IN")


async def _load_debrief_context(
    db: AsyncSession,
    user_id: str | None = None,
    session_id: str | None = None,
) -> tuple[dict | None, str | None, str | None]:
    stmt = (
        select(CoachingDebrief, SimulationSession, Customer)
        .join(SimulationSession, CoachingDebrief.session_id == SimulationSession.id)
        .outerjoin(Customer, SimulationSession.customer_id == Customer.id)
    )
    if session_id:
        stmt = stmt.where(CoachingDebrief.session_id == session_id)
    if user_id:
        stmt = stmt.where(SimulationSession.user_id == user_id)
    stmt = stmt.order_by(CoachingDebrief.created_at.desc()).limit(1)
    row = (await db.execute(stmt)).first()
    if not row:
        return None, None, None
    debrief_row, sim_row, cust_row = row
    prospect_name = None
    if cust_row and isinstance(cust_row.world_state_json, dict):
        prospect_name = ((cust_row.world_state_json.get("identity") or {}).get("full_name")) or None
    return debrief_row.report_json, sim_row.id, prospect_name


def _public_webhook_url(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return f"{base}/api/voice-agents/webhook"


async def _load_playbooks(db: AsyncSession, user: User | None = None) -> list[dict]:
    stmt = select(Product).order_by(Product.is_builtin_template.desc(), Product.created_at.desc())
    if user is not None and not is_admin_user(user):
        stmt = stmt.where((Product.is_builtin_template.is_(True)) | (Product.owner_user_id == user.id))
    else:
        stmt = stmt.where(Product.is_builtin_template.is_(True))
    rows = (await db.execute(stmt.limit(10))).scalars().all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "category": p.category,
            "selling_price": p.selling_price,
        }
        for p in rows
    ]


async def _load_latest_skill_summary(db: AsyncSession, user: User | None = None) -> dict:
    if user is not None:
        return await compute_skill_summary(db, user.id)
    latest_uid = (
        await db.execute(
            select(SimulationSession.user_id)
            .order_by(SimulationSession.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest_uid:
        return await compute_skill_summary(db, latest_uid)
    return {
        "completed_sessions": 0,
        "overall_mastery": 0,
        "level_title": "Rookie Rep",
        "recommended_drill": {
            "skill_label": "Discovery & Listening",
            "title": "Quality Skeptic Discovery Drill",
            "goal_tip": "Uncover the prospect's real pain point before quoting price.",
        },
    }


@router.get("/blueprint")
async def get_samvaad_blueprint(
    request: Request,
    language_code: str = "hi-IN",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return a ready-to-import Sarvam Voice Agent (Samvaad) blueprint connected to PitchCraft's webhook."""
    playbooks = await _load_playbooks(db, current_user)
    skill_summary = await _load_latest_skill_summary(db, current_user)
    blueprint = build_samvaad_agent_blueprint(
        webhook_url=_public_webhook_url(request),
        skill_summary=skill_summary,
        playbooks=playbooks,
        language_code=language_code,
    )
    return {
        "webhook_url": _public_webhook_url(request),
        "skill_summary": skill_summary,
        "playbooks_count": len(playbooks),
        "blueprint": blueprint,
    }


@router.post("/webhook")
async def samvaad_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """HMAC-verified webhook endpoint for Sarvam Voice Agents (Samvaad) lifecycle hooks & API tools."""
    raw_body = await request.body()
    sig = request.headers.get("X-Sarvam-Signature") or request.headers.get("X-Webhook-Signature")
    if not verify_samvaad_signature(raw_body, sig):
        raise HTTPException(status_code=401, detail="Invalid Samvaad webhook signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body.decode("utf-8") or "{}")
    except Exception:
        payload = {}

    action = str(payload.get("tool") or payload.get("event") or "get_recommended_drill").strip().lower()

    await log_credit_usage(
        db=db,
        provider="sarvam",
        unit_type="voice_agent_events",
        units_used=1,
        session_id=None,
        user_id=None,
    )
    await db.commit()

    if action == "on_start":
        return {
            "ok": True,
            "action": "on_start",
            "speech_prompt": "Welcome the sales rep warmly and ask if they want today's recommended drill.",
        }
    if action == "on_end":
        return {
            "ok": True,
            "action": "on_end",
            "speech_prompt": "Thank the rep and remind them to review their Behind-the-Curtain debrief in PitchCraft.",
        }
    if action == "list_playbooks":
        playbooks = await _load_playbooks(db, None)
        names = ", ".join(p["name"] for p in playbooks[:4])
        return {
            "ok": True,
            "action": "list_playbooks",
            "playbooks": playbooks,
            "speech_summary": f"Available playbooks include: {names}.",
        }
    if action == "get_latest_debrief":
        report_json, latest_sid, prospect_name = await _load_debrief_context(db)
        if not report_json:
            return {
                "ok": True,
                "action": "get_latest_debrief",
                "has_debrief": False,
                "speech_summary": "No completed call debrief found yet. Run a practice call in PitchCraft first.",
            }
        sc = report_json.get("methodology_scorecard") or {}
        mistakes = report_json.get("mistakes_and_missed_opportunities") or []
        top_mistake = ""
        if mistakes and isinstance(mistakes[0], dict):
            top_mistake = str(mistakes[0].get("what_went_wrong") or mistakes[0].get("insight") or "")
        speech = build_coach_briefing_script(latest_debrief=report_json, prospect_name=prospect_name)
        return {
            "ok": True,
            "action": "get_latest_debrief",
            "has_debrief": True,
            "session_id": latest_sid,
            "outcome": report_json.get("outcome"),
            "overall_score": sc.get("overall_score"),
            "grade": sc.get("grade"),
            "top_mistake": top_mistake,
            "speech_summary": speech,
        }

    # Default: get_recommended_drill
    skill_summary = await _load_latest_skill_summary(db, None)
    rec = skill_summary.get("recommended_drill") or {}
    skill_label = rec.get("skill_label") or "Discovery & Listening"
    drill_title = rec.get("title") or "Quality Skeptic Discovery Drill"
    goal_tip = rec.get("goal_tip") or "Uncover the prospect's real pain point before quoting price."
    return {
        "ok": True,
        "action": "get_recommended_drill",
        "overall_mastery": skill_summary.get("overall_mastery", 0),
        "recommended_drill": rec,
        "speech_summary": (
            f"Focus on {skill_label} next with the {drill_title}. Tip: {goal_tip}"
        ),
    }


@router.post("/dispatch")
async def dispatch_voice_agent(
    body: DispatchAgentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Dispatch a Sarvam Voice Agent (Samvaad) warm-up or follow-up call."""
    if body.target != "web_coach" and not is_admin_user(current_user):
        raise HTTPException(status_code=403, detail="Outbound calling requires an administrator")
    skill_summary = await _load_latest_skill_summary(db, current_user)
    res = await dispatch_samvaad_agent_session(
        agent_id=body.agent_id,
        target_ref=body.target,
        metadata={
            "user_id": current_user.id,
            "language_code": body.language_code,
            "recommended_drill": (skill_summary.get("recommended_drill") or {}).get("title"),
        },
    )
    await log_credit_usage(
        db=db,
        provider="sarvam",
        unit_type="voice_agent_dispatch" if res.get("status") == "dispatched" else "voice_agent_events",
        units_used=1,
        session_id=None,
        user_id=current_user.id,
    )
    await db.commit()
    return res


@router.post("/coach-briefing")
async def generate_voice_coach_briefing(
    request: Request,
    body: CoachBriefingRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Generate a live spoken AI Voice Coach briefing (Samvaad handoff) for Studio or Debrief."""
    skill_summary = await _load_latest_skill_summary(db, current_user)
    latest_debrief, debrief_sid, prospect_name = await _load_debrief_context(
        db,
        user_id=current_user.id if not is_admin_user(current_user) else None,
        session_id=body.session_id,
    )
    # Only include debrief context when explicitly requested or when no drill summary exists
    use_debrief = latest_debrief if body.session_id else None
    coach_script = build_coach_briefing_script(
        skill_summary=skill_summary,
        latest_debrief=use_debrief,
        prospect_name=prospect_name if use_debrief else None,
    )
    bcp47 = _resolve_bcp47(body.language_code)
    use_silent = body.silent_dev or (not is_admin_user(current_user) and not settings.limited_allow_voice_api)
    use_provider = "browser_fallback" if use_silent or not settings.sarvam_api_key.strip() else "sarvam"
    pinned_coach = PinnedVoiceProfile(
        provider=use_provider,  # type: ignore[arg-type]
        voice_id="aparna_en_companion" if bcp47 == "en-IN" else "simran_hi_assistant",
        voice_label="Samvaad AI Coach",
        gender="female",
        language_code=bcp47,
    )
    user_tts_limit = None if is_admin_user(current_user) else current_user.daily_tts_char_limit
    tts_res = await synthesize_pinned_customer_voice(
        db=db,
        text=coach_script,
        pinned_voice=pinned_coach,
        emotion="encouraging",
        session_id=debrief_sid if use_debrief else None,
        silent_dev_override=use_silent,
        user_id=current_user.id,
        user_tts_char_limit=user_tts_limit,
        allow_elevenlabs=False,
        tts_mode="fast" if body.tts_mode != "quality" else "quality",
        allow_sound_tags=False,
    )
    await log_credit_usage(
        db=db,
        provider="sarvam",
        unit_type="voice_agent_events",
        units_used=1,
        session_id=debrief_sid if use_debrief else None,
        user_id=current_user.id,
    )
    await db.commit()
    return {
        "coach_script": coach_script,
        "recommended_drill": skill_summary.get("recommended_next_drill") or skill_summary.get("recommended_drill"),
        "session_id": debrief_sid if use_debrief else None,
        "audio_base64": tts_res.audio_base64,
        "audio_mime_type": tts_res.mime_type,
        "use_browser_speech_fallback": tts_res.use_browser_speech_fallback,
        "provider": "browser_fallback" if tts_res.use_browser_speech_fallback else "sarvam",
        "webhook_url": _public_webhook_url(request),
    }
