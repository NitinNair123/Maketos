"""Sarvam Cowork Remote MCP (JSON-RPC 2.0) Engine.

Provides:
- Fail-closed constant-time Bearer token authentication for remote Cowork MCP connections.
- MCP tool schema definitions for 4 real PitchCraft sales coaching tools.
- Ready-to-import Cowork Agent manifest with 2 copy-paste agent prompts.
- Zero-secret-leak client action drafting (Email, WhatsApp, Calendar .ics) with offline fallback.
"""

from __future__ import annotations

import hmac
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from app.config import settings
from app.engines.llm_client import llm_router

logger = logging.getLogger(__name__)

MCP_PROTOCOL_VERSION = "2024-11-05"
MCP_SERVER_INFO = {"name": "pitchcraft-cowork-mcp", "version": "1.0.0"}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_skill_mastery",
        "description": (
            "Return the sales rep's 5-skill mastery scores, overall mastery, "
            "level title, practice streak days, and weakest skill."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Optional PitchCraft user ID. Defaults to the most recent active rep.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_latest_debrief",
        "description": (
            "Return the latest completed PitchCraft CoachingDebrief including "
            "outcome, overall score, grade, top mistake, and spoken summary."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Optional PitchCraft user ID. Defaults to the most recent debrief.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional specific session ID to fetch debrief details for.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_followup_recap",
        "description": (
            "Return grounded WhatsApp and Email follow-up recap drafts generated "
            "from the latest debrief's followup_artifacts (zero hidden buyer secrets)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Optional PitchCraft user ID. Defaults to the most recent debrief.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional specific session ID to pull follow-up templates from.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "recommend_next_drill",
        "description": (
            "Return the rep's next recommended PitchCraft practice drill including "
            "title, skill label, archetype override, difficulty, and coaching goal tip."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Optional PitchCraft user ID. Defaults to the most recent active rep.",
                }
            },
            "additionalProperties": False,
        },
    },
]

MCP_TOOL_NAMES = {tool["name"] for tool in MCP_TOOLS}


def verify_cowork_auth(auth_header: str | None) -> bool:
    """Verify Bearer token against SARVAM_COWORK_MCP_SECRET using constant-time comparison.

    Fail-closed: returns False when the secret is empty/unset or the header is missing/invalid.
    """
    secret = (getattr(settings, "sarvam_cowork_mcp_secret", "") or "").strip()
    if not secret:
        return False
    if not auth_header:
        return False
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    provided_token = parts[1].strip()
    if not provided_token:
        return False
    return hmac.compare_digest(provided_token.encode("utf-8"), secret.encode("utf-8"))


def infer_cowork_channel(instruction: str, requested_channel: str = "auto") -> str:
    """Infer target delivery channel (email | whatsapp | calendar) from natural-language instruction."""
    req = (requested_channel or "auto").strip().lower()
    if req in {"email", "whatsapp", "calendar"}:
        return req

    text = (instruction or "").lower()
    calendar_keywords = (
        "calendar",
        "invite",
        "schedule",
        "meeting",
        "book",
        "slot",
        "ics",
        "zoom",
        "google meet",
        "teams call",
        "demo tomorrow",
        "call tomorrow",
        "follow-up call",
        "followup call",
    )
    if any(kw in text for kw in calendar_keywords):
        return "calendar"

    whatsapp_keywords = (
        "whatsapp",
        "wa ",
        "text ",
        "ping",
        "sms",
        "chat message",
        "quick message",
    )
    if any(kw in text for kw in whatsapp_keywords):
        return "whatsapp"

    return "email"


def build_mailto_url(recipient_email: str | None, subject: str, body: str) -> str:
    email = (recipient_email or "").strip()
    return f"mailto:{quote(email, safe='@._+-')}?subject={quote(subject)}&body={quote(body)}"


def build_whatsapp_url(body: str) -> str:
    return f"https://wa.me/?text={quote(body)}"


def _ics_escape(value: str) -> str:
    return (
        (value or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def build_ics_content(
    title: str,
    description: str,
    attendee_name: str,
    attendee_email: str | None = None,
) -> str:
    """Generate a minimal valid RFC 5545 .ics calendar invite for a 30-minute follow-up."""
    now = datetime.now(timezone.utc)
    start = (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    end = start + timedelta(minutes=30)
    dtstamp = now.strftime("%Y%m%dT%H%M%SZ")
    dtstart = start.strftime("%Y%m%dT%H%M%SZ")
    dtend = end.strftime("%Y%m%dT%H%M%SZ")
    uid = f"pitchcraft-cowork-{int(now.timestamp())}@pitchcraft.local"

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//PitchCraft//Cowork MCP//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART:{dtstart}",
        f"DTEND:{dtend}",
        f"SUMMARY:{_ics_escape(title)}",
        f"DESCRIPTION:{_ics_escape(description)}",
        "STATUS:CONFIRMED",
    ]
    if attendee_email and attendee_email.strip():
        lines.append(
            f"ATTENDEE;CN={_ics_escape(attendee_name)};RSVP=TRUE:mailto:{attendee_email.strip()}"
        )
    lines.extend(["END:VEVENT", "END:VCALENDAR"])
    return "\r\n".join(lines) + "\r\n"


def _format_public_price(price: float | None, currency: str) -> str:
    if price is None:
        return ""
    try:
        num = float(price)
    except (TypeError, ValueError):
        return ""
    if currency.upper() == "INR":
        return f"₹{num:,.0f}"
    return f"{currency.upper()} {num:,.0f}"


def _build_offline_cowork_draft(
    *,
    channel: str,
    instruction: str,
    recipient_name: str,
    recipient_profession: str | None,
    recipient_city: str | None,
    product_name: str,
    product_price: float | None,
    product_currency: str,
    product_summary: str,
) -> dict[str, str]:
    short_instruction = " ".join((instruction or "").strip().split())
    if len(short_instruction) > 120:
        short_instruction = short_instruction[:117].rstrip() + "..."
    first_name = (recipient_name or "there").strip().split()[0]
    price_text = _format_public_price(product_price, product_currency)
    offer_line = f"{product_name} ({price_text})" if price_text else product_name
    summary_line = (product_summary or "").strip()
    if len(summary_line) > 180:
        summary_line = summary_line[:177].rstrip() + "..."
    context_note = ""
    if recipient_profession and recipient_city:
        context_note = f" for your role as {recipient_profession} in {recipient_city}"
    elif recipient_profession:
        context_note = f" for your role as {recipient_profession}"

    if channel == "whatsapp":
        subject = f"{product_name} — Quick Follow-Up"
        body_parts = [f"Hi {first_name}, thanks for speaking with me today!"]
        body_parts.append(f"As requested ({short_instruction}), here is the quick recap for {offer_line}.")
        if summary_line:
            body_parts.append(summary_line)
        body_parts.append("Let me know a good time if you have any questions.")
        body = "\n\n".join(body_parts)
        summary_for_buyer = f"Shared a quick WhatsApp follow-up on {offer_line}: {short_instruction}"
        return {"subject": subject, "body": body, "summary_for_buyer": summary_for_buyer}

    if channel == "calendar":
        subject = f"{product_name} Follow-Up Call — {recipient_name}"
        body_parts = [
            f"Scheduled follow-up with {recipient_name}{context_note}.",
            f"Agenda: {short_instruction}",
            f"Offer discussed: {offer_line}",
        ]
        if summary_line:
            body_parts.append(f"Overview: {summary_line}")
        body = "\n".join(body_parts)
        summary_for_buyer = f"Sent a calendar invite for a 30-min {product_name} follow-up ({short_instruction})."
        return {"subject": subject, "body": body, "summary_for_buyer": summary_for_buyer}

    # email
    subject = f"{product_name} — Follow-Up Details"
    lines = [
        f"Hi {first_name},",
        "",
        f"Thank you for your time on our call. Following up on your note ({short_instruction}), here are the details for {offer_line}{context_note}:",
    ]
    if summary_line:
        lines.extend(["", summary_line])
    lines.extend(
        [
            "",
            "Please reply here if you would like to walk through any specific question or schedule next steps.",
            "",
            "Best regards,",
        ]
    )
    body = "\n".join(lines)
    summary_for_buyer = f"Emailed details for {offer_line} regarding: {short_instruction}"
    return {"subject": subject, "body": body, "summary_for_buyer": summary_for_buyer}


async def draft_cowork_client_action(
    *,
    instruction: str,
    channel: str = "auto",
    recipient_name: str,
    recipient_email: str | None = None,
    recipient_profession: str | None = None,
    recipient_city: str | None = None,
    product_name: str = "the offer",
    product_price: float | None = None,
    product_currency: str = "INR",
    product_summary: str = "",
    product_verified_facts: dict[str, Any] | None = None,
    recent_transcript: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Draft a grounded, zero-secret-leak client action for email, whatsapp, or calendar.

    Strictly accepts ONLY public product facts, public buyer identity (name, profession, city),
    and recent call transcript lines. Never accepts hidden buyer budgets or reservation prices.
    """
    resolved_channel = infer_cowork_channel(instruction, channel)
    clean_name = (recipient_name or "Prospect").strip()
    clean_email = (recipient_email or "").strip() or None

    public_facts: dict[str, Any] = {}
    if isinstance(product_verified_facts, dict):
        for key in ("highlights", "features", "usp", "key_benefits", "deliverables", "pricing_notes"):
            val = product_verified_facts.get(key)
            if val:
                public_facts[key] = val

    transcript_lines: list[str] = []
    for turn in (recent_transcript or [])[-8:]:
        speaker = str(turn.get("speaker") or "speaker").strip()
        text = str(turn.get("transcript") or "").strip()
        if text:
            transcript_lines.append(f"{speaker}: {text[:240]}")

    system_prompt = (
        "You are PitchCraft Cowork, a concise sales execution assistant. "
        "Draft a polite, grounded, ready-to-send client message using ONLY the provided public product facts, "
        "public recipient details, and recent call transcript. Never invent discounts, internal budgets, or guarantees. "
        "Return strict JSON with keys: subject (string), body (string), summary_for_buyer (one short sentence)."
    )
    user_payload = {
        "channel": resolved_channel,
        "rep_instruction": instruction.strip(),
        "recipient": {
            "full_name": clean_name,
            "profession": recipient_profession,
            "city": recipient_city,
        },
        "product": {
            "name": product_name,
            "public_list_price": _format_public_price(product_price, product_currency) or None,
            "short_description": (product_summary or "")[:400],
            "verified_facts": public_facts,
        },
        "recent_call_transcript": transcript_lines,
    }

    tf_model = (getattr(settings, "sarvam_token_factory_model", "") or "").strip() or None
    subject = ""
    body = ""
    summary_for_buyer = ""
    provider = "local_rule_fallback"

    try:
        raw_text, provider_used, _ = await llm_router.generate(
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}],
            json_mode=True,
            max_tokens=450,
            temperature=0.35,
            model_override=tf_model,
        )
        if provider_used != "local_rule_fallback":
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                cand_subj = str(parsed.get("subject") or "").strip()
                cand_body = str(parsed.get("body") or "").strip()
                cand_sum = str(parsed.get("summary_for_buyer") or "").strip()
                if cand_subj and cand_body and cand_sum:
                    subject, body, summary_for_buyer = cand_subj, cand_body, cand_sum
                    provider = provider_used
    except Exception as exc:
        logger.debug("Cowork action LLM draft failed (%s); using offline fallback", type(exc).__name__)

    if not (subject and body and summary_for_buyer):
        fallback = _build_offline_cowork_draft(
            channel=resolved_channel,
            instruction=instruction,
            recipient_name=clean_name,
            recipient_profession=recipient_profession,
            recipient_city=recipient_city,
            product_name=product_name,
            product_price=product_price,
            product_currency=product_currency,
            product_summary=product_summary,
        )
        subject = fallback["subject"]
        body = fallback["body"]
        summary_for_buyer = fallback["summary_for_buyer"]
        provider = "local_rule_fallback"

    mailto_url = build_mailto_url(clean_email, subject, body) if resolved_channel == "email" else None
    whatsapp_url = build_whatsapp_url(body) if resolved_channel == "whatsapp" else None
    ics_content = (
        build_ics_content(subject, body, clean_name, clean_email)
        if resolved_channel == "calendar"
        else None
    )

    return {
        "channel": resolved_channel,
        "recipient_name": clean_name,
        "recipient_email": clean_email,
        "subject": subject,
        "body": body,
        "summary_for_buyer": summary_for_buyer,
        "mailto_url": mailto_url,
        "whatsapp_url": whatsapp_url,
        "ics_content": ics_content,
        "provider": provider,
    }


def build_cowork_manifest(mcp_url: str, skill_summary: dict | None = None) -> dict[str, Any]:
    """Build the PitchCraft Remote MCP manifest and 2 ready-to-paste Cowork Agent prompts."""
    summary = skill_summary or {}
    rec = summary.get("recommended_next_drill") or summary.get("recommended_drill") or {}
    weakest_label = rec.get("skill_label") or "Discovery & Listening"
    drill_title = rec.get("title") or "First Discovery Warm-Up"
    secret_configured = bool((getattr(settings, "sarvam_cowork_mcp_secret", "") or "").strip())

    prompts = [
        {
            "id": "morning_sales_drill_brief",
            "title": "Morning Sales Drill Brief",
            "description": "Check mastery gaps, review the latest call score, and pick today's focused practice drill.",
            "prompt": (
                "Connect to the PitchCraft MCP server and prepare my morning sales coaching brief. "
                "1) Call `get_skill_mastery` to report my overall mastery, streak, and weakest skill "
                f"(currently {weakest_label}). "
                "2) Call `get_latest_debrief` to highlight the top mistake from my last call. "
                f"3) Call `recommend_next_drill` to confirm today's drill (e.g., {drill_title}) and give me "
                "a crisp 3-bullet warm-up plan."
            ),
        },
        {
            "id": "post_call_crm_followup",
            "title": "Post-Call CRM Follow-Up",
            "description": "Pull the latest debrief outcome and grounded WhatsApp/Email recap drafts ready to send.",
            "prompt": (
                "Use the PitchCraft MCP server to prepare my post-call CRM follow-up note. "
                "1) Call `get_latest_debrief` for the outcome, overall score, grade, and speech summary. "
                "2) Call `get_followup_recap` to retrieve the grounded WhatsApp recap and Email subject/body "
                "without exposing any hidden buyer budget numbers. "
                "3) Format a concise CRM entry plus the copy-ready WhatsApp and Email messages."
            ),
        },
    ]

    return {
        "mcp_url": mcp_url,
        "protocol": "mcp-jsonrpc-2.0",
        "protocol_version": MCP_PROTOCOL_VERSION,
        "server_info": MCP_SERVER_INFO,
        "tools": MCP_TOOLS,
        "secret_configured": secret_configured,
        "prompts": prompts,
    }
