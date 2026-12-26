"""Sarvam Cowork Remote MCP (JSON-RPC 2.0) Engine.

Provides:
- Constant-time Bearer token authentication for remote Cowork MCP connections.
- MCP tool schema definitions for 4 real PitchCraft sales coaching tools.
- Ready-to-import Cowork Agent manifest with 2 copy-paste agent prompts.
"""

from __future__ import annotations

import hmac
from typing import Any

from app.config import settings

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

    Returns True when the secret is empty/unset (local development mode).
    """
    secret = (getattr(settings, "sarvam_cowork_mcp_secret", "") or "").strip()
    if not secret:
        return True
    if not auth_header:
        return False
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    provided_token = parts[1].strip()
    if not provided_token:
        return False
    return hmac.compare_digest(provided_token.encode("utf-8"), secret.encode("utf-8"))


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
