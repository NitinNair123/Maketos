"""Sarvam Cowork Remote MCP (JSON-RPC 2.0) & Private Client Actions API Router."""

from __future__ import annotations

import re
import asyncio
import httpx
from app.http_pool import get_shared_http_client
import json
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.engines.followup import parse_slot, duration_minutes

from app.api.sessions_runtime import _get_owned_session, _get_session_lock, _read_upload_bounded
from app.auth import (
    _check_csrf_origin,
    decode_access_token,
    get_current_user,
    coaching_granted,
    enforce_turn_quota,
    is_admin_user,
)
from app.config import settings
from app.database import get_db
from app.engines.cowork_mcp import (
    MCP_PROTOCOL_VERSION,
    MCP_SERVER_INFO,
    MCP_TOOLS,
    MCP_TOOL_NAMES,
    build_cowork_manifest,
    infer_cowork_channel,
    draft_cowork_client_action,
    verify_cowork_auth,
)
from app.engines.cowork_vault import (
    command_kind,
    list_shared_vault_docs,
    match_vault_docs,
    read_vault_doc_text,
    strip_cowork_wake_phrase,
)
from app.engines.rag_engine import chunk_document_text
from app.engines.skill_progression import SKILL_META, compute_skill_summary
from app.models.entities import (
    CoachingDebrief,
    Customer,
    ProactiveEvent,
    Product,
    SessionDocument,
    SessionTurn,
    SimulationSession,
    User,
)
from app.voice.router import log_credit_usage, transcribe_trainee_audio

router = APIRouter(prefix="/api/cowork", tags=["cowork"])


class CoworkActionRequest(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=500)
    channel: Literal["auto", "email", "whatsapp", "calendar"] = "auto"
    recipient_email: str | None = Field(default=None, max_length=255)


async def _resolve_cookie_user(request: Request, db: AsyncSession) -> User | None:
    """Resolve authenticated PitchCraft user solely from the session cookie (returns None if missing/invalid)."""
    cookie_token = request.cookies.get(settings.cookie_name)
    if not cookie_token:
        return None
    payload = decode_access_token(cookie_token)
    if not payload:
        return None
    user = await db.get(User, str(payload["sub"]))
    if not user or not user.is_active:
        return None
    if int(user.token_version or 1) != int(payload.get("tv", -1)):
        return None
    _check_csrf_origin(request)
    return user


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
    scoped_user: User | None = None,
) -> tuple[dict[str, Any], str | None]:
    is_non_admin_cookie = scoped_user is not None and not is_admin_user(scoped_user)
    if is_non_admin_cookie:
        req_user_id: str | None = scoped_user.id
        resolved_user_id: str | None = scoped_user.id
    else:
        req_user_id = arguments.get("user_id") if isinstance(arguments.get("user_id"), str) else None
        resolved_user_id = await _resolve_user_id(db, req_user_id)
    req_session_id = arguments.get("session_id") if isinstance(arguments.get("session_id"), str) else None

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
    """JSON-RPC 2.0 Remote MCP endpoint for Sarvam Cowork Agents.

    Requires EITHER a valid PitchCraft session cookie OR a valid Bearer token
    matching SARVAM_COWORK_MCP_SECRET. Never allows unauthenticated public access.
    """
    auth_header = request.headers.get("Authorization")
    bearer_valid = verify_cowork_auth(auth_header)
    cookie_user: User | None = None
    if not bearer_valid:
        cookie_user = await _resolve_cookie_user(request, db)
    if not bearer_valid and cookie_user is None:
        raise HTTPException(status_code=401, detail="Authentication required for Cowork MCP")

    try:
        payload = await request.json()
    except Exception:
        return _jsonrpc_error(None, -32700, "Parse error: invalid JSON body")

    if not isinstance(payload, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")

    req_id = payload.get("id")
    method = str(payload.get("method") or "").strip()
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

    if "id" not in payload and method.startswith("notifications/"):
        return Response(status_code=202)
    if method == "ping":
        return _jsonrpc_result(req_id, {})
    if method == "initialize":
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="cowork_mcp_calls",
            units_used=1,
            session_id=None,
            user_id=cookie_user.id if cookie_user else None,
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
            user_id=cookie_user.id if cookie_user else None,
        )
        await db.commit()
        return _jsonrpc_result(req_id, {"tools": MCP_TOOLS})

    if method == "tools/call":
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if tool_name not in MCP_TOOL_NAMES:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name}")

        data, telemetry_user_id = await _run_mcp_tool(
            db, tool_name, arguments, scoped_user=cookie_user
        )
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="cowork_mcp_calls",
            units_used=1,
            session_id=data.get("session_id") if isinstance(data, dict) else None,
            user_id=cookie_user.id if cookie_user else telemetry_user_id,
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


@router.post("/sessions/{session_id}/action")
async def create_cowork_session_action(
    session_id: str,
    body: CoworkActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Use the same intent routing for sidebar, debrief and voice."""
    session = await _get_owned_session(db, session_id, current_user)
    customer = await db.get(Customer, session.customer_id)
    product = await db.get(Product, session.product_id)
    if not customer or not product:
        raise HTTPException(status_code=404, detail="Session entities not found")
    result = await execute_cowork_voice_vault_command(
        db, sim_session=session, customer=customer, product=product, current_user=current_user,
        raw_transcript=body.instruction, channel=body.channel, recipient_email=body.recipient_email,
    )
    return result["action"]


@router.get("/sessions/{session_id}/actions")
async def list_cowork_session_actions(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """List saved Cowork actions (ProactiveEvent cowork_*) for a session's customer."""
    sim_session = await _get_owned_session(db, session_id, current_user)
    rows = (
        await db.execute(
            select(ProactiveEvent)
            .where(
                ProactiveEvent.customer_id == sim_session.customer_id,
                ProactiveEvent.event_type.like("cowork_%"),
            )
            .order_by(ProactiveEvent.trigger_at.desc())
        )
    ).scalars().all()

    actions: list[dict[str, Any]] = []
    for ev in rows:
        try:
            payload = json.loads(ev.message_payload) if ev.message_payload else {}
            if not isinstance(payload, dict):
                payload = {}
        except Exception:
            payload = {}
        if payload.get("session_id") != session_id:
            continue
        payload.setdefault("id", ev.id)
        payload.setdefault("channel", ev.channel_type)
        payload.setdefault("created_at", ev.trigger_at.isoformat() if ev.trigger_at else None)
        actions.append(payload)
    return actions


@router.get("/vault/docs")
async def list_cowork_vault_documents(
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """List documents stored in the shared Cowork vault (backend/shared_docs/)."""
    del current_user
    return {"docs": list_shared_vault_docs()}


async def execute_cowork_voice_vault_command(
    db: AsyncSession,
    *,
    sim_session: SimulationSession,
    customer: Customer,
    product: Product,
    current_user: User,
    raw_transcript: str,
    filename: str | None = None,
    channel: str = "auto",
    recipient_email: str | None = None,
    acquire_lock: bool = True,
) -> dict[str, Any]:
    """Match a vault doc from a Cowork voice/text command, share into RAG, draft packet, and notify buyer."""
    session_id = sim_session.id
    clean_command = strip_cowork_wake_phrase(raw_transcript) if raw_transcript else f"Share {filename}"
    kind = command_kind(clean_command)
    cancel = re.fullmatch(r"cancel (?:that|(?:the )?(?:last )?draft)", clean_command.strip(" .!"), re.I)
    change = re.fullmatch(r"(?:actually[, ]+)?(?:make it|move it to) (.+)", clean_command.strip(" .!"), re.I)
    if cancel or change:
        async with (_get_session_lock(session_id) if acquire_lock else nullcontext()):
            rows = (await db.execute(select(ProactiveEvent).where(
                ProactiveEvent.customer_id == sim_session.customer_id,
                ProactiveEvent.event_type.like("cowork_%"),
            ).order_by(ProactiveEvent.trigger_at.desc()))).scalars()
            for row in rows:
                try:
                    action = json.loads(row.message_payload)
                except (ValueError, TypeError):
                    continue
                if not isinstance(action, dict) or action.get("session_id") != session_id:
                    continue
                if action.get("status") != "draft":
                    break
                if cancel:
                    action.update(status="cancelled", ics_content=None, mailto_url=None, whatsapp_url=None)
                elif action.get("start"):
                    old = datetime.fromisoformat(action["start"])
                    try:
                        updated = parse_slot(f"{old.date()} {change[1]}", old)
                    except ValueError as exc:
                        raise HTTPException(422, str(exc)) from exc
                    if updated <= datetime.now(timezone.utc):
                        raise HTTPException(422, "Choose a future time.")
                    draft = await draft_cowork_client_action(
                        instruction=action["subject"], channel="calendar", product_name=product.name,
                        recipient_name=action["recipient_name"], recipient_email=action["recipient_email"],
                        slot=updated, minutes=action["minutes"], agenda=action.get("agenda"),
                    )
                    action.update(draft, start=updated.isoformat())
                else:
                    break
                row.message_payload = json.dumps(action, ensure_ascii=False)
                await db.commit()
                return {"matched_docs": [], "shared_rag_docs": [], "buyer_notified": False, "action": action}
        raise HTTPException(422, "No matching private draft to change. Shared files cannot be recalled.")
    if kind == "blocked":
        raise HTTPException(422, "No action taken. Nothing was shared or scheduled.")
    if recipient_email and not re.fullmatch(r"[^@\s,;:]+@[^@\s,;:]+\.[^@\s,;:]+", recipient_email):
        raise HTTPException(422, "Enter a valid recipient email.")
    turns = (await db.execute(
        select(SessionTurn).where(SessionTurn.session_id == session_id)
        .order_by(SessionTurn.turn_index.desc()).limit(12)
    )).scalars().all()
    buyer_lines = [t.transcript for t in turns if t.speaker == "customer"]
    explicit_channel = channel in ("email", "whatsapp", "calendar")
    if not filename and not explicit_channel and kind == "unknown":
        raise HTTPException(422, "Specify an action, e.g. share pricing, draft an email or schedule a demo.")
    if not filename and not explicit_channel and kind == "lookup":
        docs = match_vault_docs(clean_command, product.name, 3)
        if re.search(r"\bbudget\b", clean_command, re.I):
            answer = next((line for line in buyer_lines if re.search(r"\bbudget\b", line, re.I)),
                          "No budget statement found in recent buyer turns.")
        elif re.search(r"\b(?:recap|summari[sz]e)\b", clean_command, re.I):
            answer = "\n".join(reversed(buyer_lines[:3])) or "No buyer statements yet."
        else:
            answer = "\n".join(d["title"] + " — " + d["preview"] for d in docs)
        if not answer:
            raise HTTPException(422, "No clear match. Specify a document topic or ask for a recap.")
        return {"matched_docs": [], "shared_rag_docs": [], "buyer_notified": False,
                "action": {"id": str(uuid.uuid4()), "channel": "private", "status": "private",
                           "subject": "Private lookup", "body": answer, "buyer_notified": False}}
    sharing = bool(filename) or (kind == "share" and (not explicit_channel or
                  (sim_session.status == "active" and re.search(r"\bshare\b", clean_command, re.I) is not None)))
    matched_docs: list[dict[str, Any]] = []
    if (filename or "").strip():
        try:
            safe_name, text = read_vault_doc_text(filename or "")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        title = next((ln.strip().lstrip("#").strip() for ln in text.splitlines() if ln.strip()), safe_name)
        matched_docs = [
            {
                "filename": safe_name,
                "title": title,
                "category": "Shared Vault",
                "size_bytes": len(text.encode("utf-8")),
                "preview": text[:180],
                "text": text,
                "score": 100.0,
            }
        ]
    elif sharing:
        matched_docs = match_vault_docs(clean_command, product.name, 3)
        if not matched_docs and re.fullmatch(r"(?:send|share) (?:him |her )?(?:that|it|that document|that sheet)", clean_command.strip(" .!"), re.I):
            for line in buyer_lines:
                if re.search(r"\b(?:never mind|no need|already have|got it|received)\b", line, re.I):
                    break
                if re.search(r"\b(?:share|send|show)\b", line, re.I):
                    matched_docs = match_vault_docs(line, product.name, 3)
                    break
    if sharing and not matched_docs:
        raise HTTPException(422, "No clear match for this product. Choose a vault file or specify the topic.")
    if sharing and sim_session.status != "active":
        raise HTTPException(409, "This call has ended. Choose email or WhatsApp to prepare a private draft.")

    # Build doc-grounded instruction for Cowork draft (zero hidden buyer secrets)
    doc_snippets = "\n".join(
        f"- Document '{d['filename']}' ({d['title']}): {d['text'][:380].strip()}"
        for d in matched_docs
    )
    enriched_instruction = (
        f"{clean_command}\n\n"
        f"Attach/share key details from these approved vault documents:\n{doc_snippets}"
    )

    ws = customer.world_state_json if isinstance(customer.world_state_json, dict) else {}
    identity = ws.get("identity") if isinstance(ws.get("identity"), dict) else {}
    recent_transcript = [
        {"speaker": t.speaker, "transcript": t.transcript} for t in reversed(turns)
    ]
    safe_channel = infer_cowork_channel(clean_command, channel)
    if not explicit_channel and kind == "calendar":
        safe_channel = "calendar"
    if sharing:
        safe_channel = "whatsapp" if channel == "whatsapp" else "email"
    slot, minutes, agenda = None, 30, None
    if safe_channel == "calendar":
        now = datetime.now(timezone.utc)
        try:
            if re.fullmatch(r"(?:schedule|book|prepare) (?:what we (?:just )?agreed|(?:the )?agreed callback)", clean_command.strip(" .!"), re.I):
                agreed = next(((t.state_snapshot_json or {}).get("_callback") for t in turns
                               if t.speaker == "customer" and (t.state_snapshot_json or {}).get("_callback")), None)
                if not agreed:
                    raise ValueError("No confirmed callback found. Specify a day and time in IST.")
                slot, minutes = datetime.fromisoformat(agreed["start"]), agreed["minutes"]
                agenda = agreed.get("agenda")
            else:
                slot = parse_slot(clean_command, now)
                minutes = duration_minutes(clean_command)
            if slot <= now:
                raise ValueError("That time has passed. Specify a future time in IST.")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    draft = await draft_cowork_client_action(
        instruction=enriched_instruction if sharing else clean_command,
        slot=slot, minutes=minutes, agenda=agenda,
        channel=safe_channel,
        recipient_name=str(identity.get("full_name") or customer.full_name or "Prospect").strip(),
        recipient_email=recipient_email,
        recipient_profession=str(identity.get("profession") or "").strip() or None,
        recipient_city=str(identity.get("city") or "").strip() or None,
        product_name=product.name,
        product_price=product.selling_price,
        product_currency=product.currency or "INR",
        product_summary=product.short_description or "",
        product_verified_facts=product.verified_facts_json or {},
        recent_transcript=recent_transcript,
    )

    resolved_channel = draft["channel"]
    action_id = str(uuid.uuid4())
    now_dt = datetime.now(timezone.utc)
    created_at = now_dt.isoformat()
    buyer_notified = False
    shared_rag_docs: list[dict[str, Any]] = []

    lock_ctx = _get_session_lock(session_id) if acquire_lock else nullcontext()
    async with lock_ctx:
        await db.refresh(sim_session)
        await db.refresh(customer)

        if sharing and sim_session.status != "active":
            raise HTTPException(409, "Call ended before sharing. No document was shared.")
        # Share each matched vault doc into SessionDocument (In-Call RAG) if not already shared
        existing_names = {
            row[0]
            for row in (
                await db.execute(
                    select(SessionDocument.filename).where(SessionDocument.session_id == session_id)
                )
            ).all()
        }
        for d in matched_docs:
            if d["filename"] in existing_names:
                continue
            chunks = chunk_document_text(d["text"])
            rag_doc = SessionDocument(
                session_id=session_id,
                user_id=current_user.id,
                filename=d["filename"],
                parser_provider="cowork_vault",
                full_text=d["text"],
                chunks_json=chunks,
            )
            db.add(rag_doc)
            await db.flush()
            shared_rag_docs.append(
                {
                    "id": rag_doc.id,
                    "filename": rag_doc.filename,
                    "provider": rag_doc.parser_provider,
                    "chunk_count": len(chunks),
                    "preview": d["preview"],
                    "created_at": rag_doc.created_at.isoformat() if rag_doc.created_at else created_at,
                }
            )

        buyer_notified = bool(shared_rag_docs)
        action_payload = {
            "session_id": session_id,
            "agenda": agenda,
            "start": slot.isoformat() if slot else None,
            "minutes": minutes if slot else None,
            "status": ("shared" if buyer_notified else "already_shared") if sharing else "draft",
            "id": action_id,
            "channel": resolved_channel,
            "recipient_name": draft["recipient_name"],
            "recipient_email": draft["recipient_email"],
            "subject": draft["subject"],
            "body": draft["body"],
            "summary_for_buyer": draft["summary_for_buyer"],
            "mailto_url": draft["mailto_url"],
            "whatsapp_url": draft["whatsapp_url"],
            "ics_content": draft["ics_content"],
            "provider": draft["provider"],
            "buyer_notified": buyer_notified,
            "shared_rag_docs": shared_rag_docs,
            "shared_files": [d["filename"] for d in matched_docs],
            "created_at": created_at,
        }

        db.add(
            ProactiveEvent(
                id=action_id,
                customer_id=sim_session.customer_id,
                event_type=f"cowork_{resolved_channel}",
                channel_type=resolved_channel,
                message_payload=json.dumps(action_payload, ensure_ascii=False),
                trigger_at=now_dt,
                is_consumed=True,
            )
        )
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="cowork_mcp_calls",
            units_used=1,
            session_id=sim_session.id,
            user_id=current_user.id,
        )
        await db.commit()

    return {
        "transcript": raw_transcript or clean_command,
        "command": clean_command,
        "matched_docs": [
            {
                "filename": d["filename"],
                "title": d["title"],
                "category": d["category"],
                "score": d["score"],
            }
            for d in matched_docs
        ],
        "shared_rag_docs": shared_rag_docs,
        "action": action_payload,
        "buyer_notified": buyer_notified,
    }


@router.post("/sessions/{session_id}/voice-command")
async def cowork_voice_command(
    session_id: str,
    transcript: str | None = Form(default=None),
    channel: str = Form(default="auto"),
    recipient_email: str | None = Form(default=None),
    filename: str | None = Form(default=None),
    audio_file: UploadFile | None = File(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Wake Cowork vocally (or via text/quick-pick) to find & share a vault doc directly on the live call."""
    sim_session = await _get_owned_session(db, session_id, current_user)
    customer = await db.get(Customer, sim_session.customer_id)
    product = await db.get(Product, sim_session.product_id)
    if not customer or not product:
        raise HTTPException(status_code=404, detail="Session entities not found")

    raw_transcript = (transcript or "").strip()
    if not raw_transcript and audio_file is not None:
        audio_bytes = await _read_upload_bounded(audio_file)
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio recording for Cowork command")
        ws_lang = "hinglish"
        if isinstance(customer.world_state_json, dict):
            ws_lang = str(((customer.world_state_json.get("psych") or {}).get("language_style")) or "hinglish")
        try:
            stt_res = await transcribe_trainee_audio(
                db=db,
                audio_bytes=audio_bytes,
                filename=audio_file.filename or "cowork.webm",
                language_hint=ws_lang,
                session_id=session_id,
                user_id=current_user.id,
            )
            await db.commit()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raw_transcript = (stt_res.transcript or "").strip()

    if not raw_transcript and not (filename or "").strip():
        raise HTTPException(status_code=400, detail="No voice command or document filename provided")

    return await execute_cowork_voice_vault_command(
        db,
        sim_session=sim_session,
        customer=customer,
        product=product,
        current_user=current_user,
        raw_transcript=raw_transcript,
        filename=filename,
        channel=channel,
        recipient_email=recipient_email,
    )


# This catalog intentionally has no database dependency or account identifiers.
# Both hosted assistants can coach against the same drills as the simulator.
@router.get("/practice/drills")
async def practice_drills() -> dict:
    return {"drills": [
        {"skill": key, "title": meta["label"], "goal": meta["goal_tip"],
         "difficulty": meta["recommended_difficulty"]}
        for key, meta in SKILL_META.items()
    ]}


def _practice_enabled(user: User) -> bool:
    return bool(user.is_active and coaching_granted(user)
                and settings.sarvam_practice_agent_id and settings.sarvam_api_key)


@router.get("/practice/coach")
async def private_coach_status(current_user: User = Depends(get_current_user)):
    return {"enabled": _practice_enabled(current_user)}


async def _coach_turn(skill: str, score: int | None) -> str:
    # Only canonical drill metadata and a numeric score leave PitchCraft.
    meta = SKILL_META[skill]
    prompt = json.dumps({"skill": meta["label"], "difficulty": meta["recommended_difficulty"],
                         "score": score, "goal": meta["goal_tip"]}, ensure_ascii=False)
    base = "https://chat.sarvamclaw.sarvam.ai/v1"
    headers = {"Authorization": f"Bearer {settings.sarvam_api_key}", "X-Panja-Origin": "managed_agents"}
    agent = settings.sarvam_practice_agent_id
    client = get_shared_http_client()
    # Deployment can change an agent's sharing scope. Fail closed before sending scores.
    info = await client.get(f"https://chat.sarvamclaw.sarvam.ai/v2/agents/{agent}", headers=headers, timeout=6)
    info.raise_for_status()
    profile = info.json()
    if profile.get("scope") != "user" or profile.get("isOwnedByMe") is not True:
        raise ValueError("Private agent required")
    conversation = await client.post(base + "/conversations", headers=headers, json={"agentId": agent}, timeout=8)
    conversation.raise_for_status()
    payload = {"id": conversation.json()["id"], "agentId": agent,
               "message": {"id": str(uuid.uuid4()), "role": "user",
                           "parts": [{"type": "text", "text": prompt}]}}
    reply = await client.post(base + "/responses", headers=headers, json=payload, timeout=30)
    reply.raise_for_status()
    parts = []
    finished = False
    for line in reply.text.splitlines():
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if not body or body == "[DONE]":
            continue
        event = json.loads(body)
        if event.get("type") == "text-delta":
            parts.append(event["delta"])
        elif event.get("type") == "error":
            raise ValueError("Agent error")
        elif event.get("type") == "finish":
            finished = True
    result = "".join(parts).strip()
    if not finished or not result:
        raise ValueError("Incomplete agent response")
    return result[:1600]


@router.post("/practice/coach")
async def private_coach(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not _practice_enabled(current_user):
        raise HTTPException(status_code=403, detail="Private coach not linked")
    await enforce_turn_quota(db, current_user)
    summary = await compute_skill_summary(db, current_user.id)
    skill = summary["recommended_next_drill"]["skill_key"]
    score = next((s["score"] for s in summary["skills"] if s["key"] == skill and s.get("rated")), None)
    try:
        reply = await asyncio.wait_for(_coach_turn(skill, score), timeout=40)
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(status_code=502, detail="The hosted coach could not finish this turn.") from None
    await log_credit_usage(db, "sarvam", "turns", 1, user_id=current_user.id)
    await db.commit()
    return {"reply": reply, "provider": "sarvam_managed_agents", "skill": skill}


@router.post("/practice/mcp")
async def practice_mcp(request: Request):
    """Stateless, public, read-only MCP server. Never route to the private tools."""
    try:
        msg = await request.json()
    except ValueError:
        return _jsonrpc_error(None, -32700, "Parse error")
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _jsonrpc_error(None, -32600, "Invalid request")
    method, rid = msg["method"], msg.get("id")
    params = msg.get("params", {})
    if not isinstance(params, dict):
        return _jsonrpc_error(rid, -32602, "Invalid params")
    if "id" not in msg and method.startswith("notifications/"):
        return Response(status_code=202)
    if method == "initialize":
        version = params.get("protocolVersion")
        supported = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
        return _jsonrpc_result(rid, {
            "protocolVersion": version if version in supported else supported[1],
            "serverInfo": {"name": "pitchcraft-practice", "version": "1.0.0"},
            "capabilities": {"tools": {}},
        })
    if method == "ping":
        return _jsonrpc_result(rid, {})
    name = "list_pitchcraft_drills"
    if method == "tools/list":
        return _jsonrpc_result(rid, {"tools": [{
            "name": name, "description": "Read PitchCraft sales drills, difficulty and coaching goals.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        }]})
    if method == "tools/call":
        if params.get("name") != name or params.get("arguments", {}) != {}:
            return _jsonrpc_error(rid, -32602, "Only the public drill catalog is available")
        catalog = await practice_drills()
        return _jsonrpc_result(rid, {"content": [{"type": "text", "text": json.dumps(catalog)}],
                                     "structuredContent": catalog})
    return _jsonrpc_error(rid, -32601, "Method not found")
