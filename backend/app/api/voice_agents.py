"""Sarvam Voice Agents (Samvaad) Blueprint, Webhook Tools & Session Dispatch API."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, is_admin_user
from app.config import settings
from app.database import get_db
from app.engines.samvaad_agent import (
    build_samvaad_agent_blueprint,
    dispatch_samvaad_agent_session,
    verify_samvaad_signature,
)
from app.engines.skill_progression import compute_skill_summary
from app.models.entities import CoachingDebrief, Product, SimulationSession, User
from app.voice.router import log_credit_usage

router = APIRouter(prefix="/api/voice-agents", tags=["voice-agents"])


class DispatchAgentRequest(BaseModel):
    target: str = Field(default="web_coach", min_length=1, max_length=120)
    agent_id: str | None = Field(default=None, max_length=120)
    language_code: str = Field(default="hi-IN", max_length=16)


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
        unit_type="voice_agent_events",
        units_used=1,
        session_id=None,
        user_id=current_user.id,
    )
    await db.commit()
    return res
