"""Sarvam Voice Agents (Samvaad) Integration Engine.

Provides:
- HMAC-SHA256 webhook signature verification for Samvaad API tools & lifecycle hooks.
- Ready-to-import Samvaad agent blueprint generation (instructions, greeting, voices, webhook tools).
- Outbound / custom Samvaad agent session dispatch with 60s failure cooldown.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time

from app.config import settings
from app.http_pool import get_shared_http_client

logger = logging.getLogger(__name__)

_COOLDOWN_S = 60.0
_cooldown_until: float = 0.0


def reset_samvaad_cooldown() -> None:
    global _cooldown_until
    _cooldown_until = 0.0


def verify_samvaad_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verify HMAC-SHA256 webhook signature when SARVAM_VOICE_AGENT_WEBHOOK_SECRET is configured."""
    secret = (settings.sarvam_voice_agent_webhook_secret or "").strip()
    if not secret:
        return True
    if not signature_header:
        return False
    provided = signature_header.strip()
    if provided.lower().startswith("sha256="):
        provided = provided[7:].strip()
    expected = hmac.new(secret.encode("utf-8"), raw_body or b"", hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.lower(), provided.lower())


def build_samvaad_agent_blueprint(
    webhook_url: str,
    skill_summary: dict | None = None,
    playbooks: list[dict] | None = None,
    language_code: str = "hi-IN",
) -> dict:
    """Build a ready-to-import Sarvam Voice Agent (Samvaad) blueprint linked to PitchCraft's webhook tools."""
    summary = skill_summary or {}
    rec = summary.get("recommended_drill") or {}
    weakest_label = rec.get("skill_label") or "Discovery & Listening"
    playbook_names = [p.get("name", "") for p in (playbooks or [])[:5] if p.get("name")]
    pb_text = ", ".join(playbook_names) if playbook_names else "RankBoost Live, FlowSync Ops CRM, ShieldPay Smart POS"

    return {
        "name": "PitchCraft Coach Agent (Samvaad)",
        "platform": "sarvam_voice_agents",
        "language_code": language_code,
        "stt_model": settings.sarvam_stt_model,
        "tts_model": settings.sarvam_tts_model,
        "llm_model": settings.sarvam_llm_model,
        "greeting": (
            "Namaste! Main PitchCraft Coach bol raha hoon. "
            "Aapki pichhli sales call dekh kar bataun ki aaj kaunsa skill practice karna hai?"
        ),
        "instructions": (
            "You are the PitchCraft Voice Coach on Sarvam Voice Agents (Samvaad). "
            "You warm up Indian sales reps over a short phone/web call in Hinglish, English, or regional languages. "
            f"Their current focus skill is {weakest_label}. Available playbooks: {pb_text}. "
            "Always call the `get_recommended_drill` tool before recommending a drill, and `list_playbooks` if they ask what products exist. "
            "Keep replies crisp (1-2 spoken sentences) and encouraging."
        ),
        "lifecycle_hooks": {
            "on_start": {"url": webhook_url, "method": "POST", "body": {"event": "on_start"}},
            "on_end": {"url": webhook_url, "method": "POST", "body": {"event": "on_end"}},
        },
        "api_tools": [
            {
                "name": "get_latest_debrief",
                "description": "Fetch the sales rep's most recent post-call debrief summary, score, grade, and top coaching fix.",
                "url": webhook_url,
                "method": "POST",
                "trigger": "ai_decides",
                "payload_example": {"tool": "get_latest_debrief"},
            },
            {
                "name": "get_recommended_drill",
                "description": "Fetch the sales rep's weakest skill and next recommended practice drill from PitchCraft.",
                "url": webhook_url,
                "method": "POST",
                "trigger": "ai_decides",
                "payload_example": {"tool": "get_recommended_drill"},
            },
            {
                "name": "list_playbooks",
                "description": "List available product sales playbooks inside PitchCraft.",
                "url": webhook_url,
                "method": "POST",
                "trigger": "ai_decides",
                "payload_example": {"tool": "list_playbooks"},
            },
        ],
        "agent_id_configured": bool((settings.sarvam_voice_agent_id or "").strip()),
        "webhook_secret_configured": bool((settings.sarvam_voice_agent_webhook_secret or "").strip()),
    }


def build_coach_briefing_script(
    skill_summary: dict | None = None,
    latest_debrief: dict | None = None,
    prospect_name: str | None = None,
) -> str:
    """Build a crisp 1-2 sentence spoken briefing for the Samvaad AI Voice Coach."""
    summary = skill_summary or {}
    rec = summary.get("recommended_next_drill") or summary.get("recommended_drill") or {}
    skill_label = rec.get("skill_label") or "Discovery & Listening"
    drill_title = rec.get("title") or "Quality Skeptic Discovery Drill"
    goal_tip = rec.get("goal_tip") or "Uncover the buyer's real pain point before quoting price."

    if latest_debrief:
        sc = latest_debrief.get("methodology_scorecard") or {}
        score = sc.get("overall_score")
        grade = sc.get("grade")
        outcome = str(latest_debrief.get("outcome") or "completed").replace("_", " ")
        mistakes = latest_debrief.get("mistakes_and_missed_opportunities") or []
        top_fix = ""
        if mistakes and isinstance(mistakes[0], dict):
            top_fix = str(mistakes[0].get("what_went_wrong") or mistakes[0].get("insight") or "").strip()
        if len(top_fix) > 110:
            top_fix = top_fix[:107].rsplit(" ", 1)[0] + "..."
        who = prospect_name.split()[0] if prospect_name else "your prospect"
        score_part = f" at {score}/100 (Grade {grade})" if score is not None and grade else ""
        fix_part = f" Key fix: {top_fix}" if top_fix else f" Next, practice {drill_title}."
        return f"On your call with {who}, you finished {outcome}{score_part}.{fix_part}"

    return (
        f"Your current focus skill is {skill_label}. "
        f"Try the {drill_title} next — {goal_tip}"
    )


def build_post_call_voice_agent_handoff(
    report: dict,
    session_id: str,
    prospect_name: str,
    language_code: str = "hi-IN",
) -> dict:
    """Build the core post-call handoff payload linking every debrief directly to Sarvam Voice Agents (Samvaad)."""
    followup = report.get("followup_artifacts") or {}
    rec = followup.get("recommended_drill") or {}
    focus_skill = str(rec.get("skill_label") or "Discovery & Listening")
    drill_title = str(rec.get("title") or "Quality Skeptic Discovery Drill")
    coach_script = build_coach_briefing_script(
        skill_summary={"recommended_next_drill": rec},
        latest_debrief=report,
        prospect_name=prospect_name,
    )
    return {
        "session_id": session_id,
        "language_code": language_code,
        "coach_script": coach_script,
        "focus_skill": focus_skill,
        "drill_title": drill_title,
        "webhook_tools": ["get_latest_debrief", "get_recommended_drill", "list_playbooks"],
        "agent_ready": outbound_configured(),
    }


def outbound_configured() -> bool:
    return settings.sarvam_voice_agent_version > 0 and all(
        value.strip() for value in (
            settings.sarvam_voice_agent_token, settings.sarvam_voice_agent_id,
            settings.sarvam_voice_agent_org_id, settings.sarvam_voice_agent_workspace_id,
            settings.sarvam_voice_agent_connection_id, settings.sarvam_voice_agent_phone,
        )
    )


async def dispatch_samvaad_agent_session(
    agent_id: str | None,
    target_ref: str,
    metadata: dict | None = None,
) -> dict:
    """Trigger a live Samvaad Voice Agent session when agent_id & API key are configured."""
    global _cooldown_until
    import re
    from urllib.parse import quote

    resolved_id = settings.sarvam_voice_agent_id.strip()
    if not outbound_configured() or target_ref == "web_coach":
        return {
            "status": "blueprint_ready",
            "provider": "samvaad_blueprint",
            "agent_id": resolved_id or None,
            "message": "Outbound calls require a configured Voice Agents workspace, deployment, telephony and a phone number.",
        }
    if (agent_id and agent_id != resolved_id) or not re.fullmatch(r"\+[1-9]\d{7,14}", target_ref):
        return {"status": "invalid_target", "provider": "samvaad_blueprint"}
    if time.monotonic() < _cooldown_until:
        return {
            "status": "cooldown",
            "provider": "samvaad_blueprint",
            "agent_id": resolved_id,
            "message": "Samvaad API temporarily in cooldown; try again shortly.",
        }

    org = quote(settings.sarvam_voice_agent_org_id.strip(), safe="")
    workspace = quote(settings.sarvam_voice_agent_workspace_id.strip(), safe="")
    base = settings.sarvam_voice_agent_base_url.rstrip("/")
    url = f"{base}/scheduling/v1/orgs/{org}/workspaces/{workspace}/outbounds"
    try:
        client = get_shared_http_client()
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {settings.sarvam_voice_agent_token.strip()}"},
            json={
                "app_config": {
                    "app_id": resolved_id,
                    "app_version": settings.sarvam_voice_agent_version,
                    "connection_config": {
                        "connection_id": settings.sarvam_voice_agent_connection_id.strip(),
                        "agent_phone_number": settings.sarvam_voice_agent_phone.strip(),
                    },
                    "agent_variables": metadata or {},
                },
                "user_config": {"user_phone_number": target_ref},
            },
            timeout=15.0,
        )
        if resp.status_code in (401, 403, 429):
            _cooldown_until = time.monotonic() + _COOLDOWN_S
            logger.warning("Samvaad dispatch returned HTTP %s; entering 60s cooldown", resp.status_code)
            return {
                "status": "provider_error",
                "http_status": resp.status_code,
                "provider": "samvaad_voice_agents",
                "agent_id": resolved_id,
            }
        resp.raise_for_status()
        if not resp.json().get("attempt_id"):
            raise ValueError("No outbound attempt ID")
        return {
            "status": "dispatched",
            "provider": "samvaad_voice_agents",
            "agent_id": resolved_id,
            "data": resp.json(),
        }
    except Exception as exc:
        logger.warning("Samvaad dispatch failed: %s", exc)
        return {
            "status": "provider_error",
            "provider": "samvaad_voice_agents",
            "agent_id": resolved_id,
            "message": str(exc)[:180],
        }
