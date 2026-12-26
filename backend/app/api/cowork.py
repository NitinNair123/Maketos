"""Sarvam Cowork Remote MCP (JSON-RPC 2.0) API Router."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.engines.cowork_mcp import (
    MCP_PROTOCOL_VERSION,
    MCP_SERVER_INFO,
    MCP_TOOLS,
    MCP_TOOL_NAMES,
    build_cowork_manifest,
    verify_cowork_auth,
)
from app.engines.skill_progression import compute_skill_summary
from app.models.entities import CoachingDebrief, Customer, Product, SimulationSession, User
from app.voice.router import log_credit_usage

router = APIRouter(prefix="/api/cowork", tags=["cowork"])


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any | None = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _public_mcp_url(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return f"{base}/api/cowork/mcp"


async def _resolve_user_id(db: AsyncSession, requested_user_id: str | None) -> str | None:
    if requested_user_id and str(requested_user_id).strip():
        return str(requested_user_id).strip()
    latest_uid = (
        await db.execute(
            select(SimulationSession.user_id)
            .order_by(SimulationSession.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return latest_uid


async def _load_latest_debrief_row(
    db: AsyncSession,
    user_id: str | None = None,
    session_id: str | None = None,
) -> tuple[CoachingDebrief, SimulationSession, Customer | None, Product | None] | None:
    stmt = (
        select(CoachingDebrief, SimulationSession, Customer, Product)
        .join(SimulationSession, CoachingDebrief.session_id == SimulationSession.id)
        .outerjoin(Customer, SimulationSession.customer_id == Customer.id)
        .outerjoin(Product, SimulationSession.product_id == Product.id)
    )
    if session_id:
        stmt = stmt.where(CoachingDebrief.session_id == session_id)
    if user_id:
        stmt = stmt.where(SimulationSession.user_id == user_id)
    stmt = stmt.order_by(CoachingDebrief.created_at.desc()).limit(1)
    row = (await db.execute(stmt)).first()
    if not row:
        return None
    return row[0], row[1], row[2], row[3]


async def _run_mcp_tool(
    db: AsyncSession,
    tool_name: str,
    arguments: dict[str, Any],
) -> tuple[dict[str, Any], str | None]:
    req_user_id = arguments.get("user_id") if isinstance(arguments.get("user_id"), str) else None
    req_session_id = arguments.get("session_id") if isinstance(arguments.get("session_id"), str) else None
    resolved_user_id = await _resolve_user_id(db, req_user_id)

    if tool_name == "get_skill_mastery":
        if not resolved_user_id:
            data = {
                "completed_sessions": 0,
                "overall_mastery": 0,
                "level_title": "Starter",
                "practice_streak_days": 0,
                "skills": [],
                "weakest_skill": {
                    "key": "discovery",
                    "label": "Discovery & Listening",
                    "score": 0,
                },
            }
            return data, None

        summary = await compute_skill_summary(db, resolved_user_id)
        skills = summary.get("skills") or []
        rec = summary.get("recommended_next_drill") or {}
        weakest_skill = None
        if skills:
            weakest = min(skills, key=lambda s: int(s.get("score", 0)))
            weakest_skill = {
                "key": weakest.get("key"),
                "label": weakest.get("label"),
                "score": weakest.get("score", 0),
            }
        elif rec:
            weakest_skill = {
                "key": rec.get("skill_key"),
                "label": rec.get("skill_label"),
                "score": 0,
            }
        return {
            "completed_sessions": summary.get("completed_sessions", 0),
            "overall_mastery": summary.get("overall_mastery", 0),
            "level_title": summary.get("level_title", "Starter"),
            "practice_streak_days": summary.get("practice_streak_days", 0),
            "skills": skills,
            "weakest_skill": weakest_skill,
        }, resolved_user_id

    if tool_name == "recommend_next_drill":
        if resolved_user_id:
            summary = await compute_skill_summary(db, resolved_user_id)
            rec = summary.get("recommended_next_drill") or {}
        else:
            rec = {}
        return {
            "title": rec.get("title") or "First Discovery Warm-Up",
            "skill_key": rec.get("skill_key") or "discovery",
            "skill_label": rec.get("skill_label") or "Discovery & Listening",
            "archetype_override": rec.get("archetype_override") or "quality_skeptic",
            "difficulty": rec.get("difficulty") or "easy",
            "goal_tip": rec.get("goal_tip")
            or "Ask 2 open-ended questions about their current situation and pain before pitching features or price.",
        }, resolved_user_id

    if tool_name == "get_latest_debrief":
        row = await _load_latest_debrief_row(db, user_id=req_user_id, session_id=req_session_id)
        if not row:
            return {
                "has_debrief": False,
                "session_id": None,
                "outcome": None,
                "overall_score": None,
                "grade": None,
                "top_mistake": None,
                "speech_summary": "No completed call debrief found yet. Run a practice call in PitchCraft first.",
            }, resolved_user_id

        debrief_row, sim_row, cust_row, prod_row = row
        report = debrief_row.report_json if isinstance(debrief_row.report_json, dict) else {}
        scorecard = report.get("methodology_scorecard") or {}
        mistakes = report.get("mistakes_and_missed_opportunities") or []
        top_mistake = None
        if mistakes and isinstance(mistakes[0], dict):
            top_mistake = str(
                mistakes[0].get("what_went_wrong")
                or mistakes[0].get("insight")
                or mistakes[0].get("mistake")
                or ""
            ).strip() or None

        outcome = report.get("outcome") or sim_row.final_outcome
        overall_score = scorecard.get("overall_score")
        grade = scorecard.get("grade")
        prospect_name = cust_row.full_name if cust_row else "the prospect"
        product_name = prod_row.name if prod_row else "your offer"
        summary_parts = [f"Latest call with {prospect_name} on {product_name} ended as {outcome}."]
        if overall_score is not None and grade:
            summary_parts.append(f"Score: {overall_score}/100 (Grade {grade}).")
        if top_mistake:
            summary_parts.append(f"Top fix: {top_mistake}")

        return {
            "has_debrief": True,
            "session_id": sim_row.id,
            "product_name": prod_row.name if prod_row else None,
            "prospect_name": cust_row.full_name if cust_row else None,
            "outcome": outcome,
            "overall_score": overall_score,
            "grade": grade,
            "top_mistake": top_mistake,
            "speech_summary": " ".join(summary_parts),
        }, sim_row.user_id

    # get_followup_recap
    row = await _load_latest_debrief_row(db, user_id=req_user_id, session_id=req_session_id)
    if not row:
        return {
            "has_followup": False,
            "session_id": None,
            "whatsapp_recap": "",
            "email_subject": "",
            "email_body": "",
            "recommended_drill": None,
        }, resolved_user_id

    debrief_row, sim_row, cust_row, prod_row = row
    report = debrief_row.report_json if isinstance(debrief_row.report_json, dict) else {}
    artifacts = report.get("followup_artifacts") or {}
    return {
        "has_followup": bool(artifacts),
        "session_id": sim_row.id,
        "product_name": prod_row.name if prod_row else None,
        "prospect_name": cust_row.full_name if cust_row else None,
        "outcome": report.get("outcome") or sim_row.final_outcome,
        "whatsapp_recap": artifacts.get("whatsapp_recap") or "",
        "email_subject": artifacts.get("email_subject") or "",
        "email_body": artifacts.get("email_body") or "",
        "recommended_drill": artifacts.get("recommended_drill"),
    }, sim_row.user_id


@router.get("/manifest")
async def get_cowork_manifest(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return the PitchCraft Cowork Remote MCP manifest and ready-to-paste agent prompts."""
    skill_summary = await compute_skill_summary(db, current_user.id)
    return build_cowork_manifest(_public_mcp_url(request), skill_summary=skill_summary)


@router.post("/mcp")
async def cowork_mcp_rpc(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """JSON-RPC 2.0 Remote MCP endpoint for Sarvam Cowork Agents."""
    auth_header = request.headers.get("Authorization")
    if not verify_cowork_auth(auth_header):
        raise HTTPException(status_code=401, detail="Invalid or missing Cowork MCP bearer token.")

    try:
        payload = await request.json()
    except Exception:
        return _jsonrpc_error(None, -32700, "Parse error: invalid JSON body")

    if not isinstance(payload, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")

    req_id = payload.get("id")
    method = str(payload.get("method") or "").strip()
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

    if method == "initialize":
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="cowork_mcp_calls",
            units_used=1,
            session_id=None,
            user_id=None,
        )
        await db.commit()
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "serverInfo": MCP_SERVER_INFO,
                "capabilities": {"tools": {}},
            },
        )

    if method == "tools/list":
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="cowork_mcp_calls",
            units_used=1,
            session_id=None,
            user_id=None,
        )
        await db.commit()
        return _jsonrpc_result(req_id, {"tools": MCP_TOOLS})

    if method == "tools/call":
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if tool_name not in MCP_TOOL_NAMES:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name}")

        data, telemetry_user_id = await _run_mcp_tool(db, tool_name, arguments)
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="cowork_mcp_calls",
            units_used=1,
            session_id=data.get("session_id") if isinstance(data, dict) else None,
            user_id=telemetry_user_id,
        )
        await db.commit()
        return _jsonrpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": json.dumps(data)}],
                "structuredContent": data,
            },
        )

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
