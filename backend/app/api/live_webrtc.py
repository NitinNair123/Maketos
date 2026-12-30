"""Native Gemini Live 1 & Duplex 1 Browser WebRTC Session Bootstrap, Gate Tool & Turn Sync.

Keeps GEMINI_API_KEY 100% server-side by minting interaction-scoped ephemeral
`auth_tokens/...` for browser WebRTC, while enforcing PitchCraft's Information-Barrier
Disclosure Policy, 7-Rule Close Gate, RAG verification, and SessionTurn persistence.
"""

from datetime import datetime, timezone
import logging
import sys
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.sessions_runtime import (
    _get_owned_session,
    _get_session_lock,
    _schedule_rubric_task,
)
from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.engines.conversation_engine import (
    _clean_spoken_reply,
    _record_spoken_budget_claim,
    apply_customer_disconnect_if_spoken,
)
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.languages import get_language_spec
from app.engines.offer_parser import SyncTurnSignals, parse_sync_turn_signals
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.skill_progression import compute_coach_whisper, invalidate_skill_summary_cache
from app.http_pool import get_shared_http_client
from app.models.domain import CustomerWorldState
from app.models.entities import Customer, Product, SessionTurn, SimulationSession, User
from app.prompts.registry import SPEAKER_SYSTEM_TEMPLATE
from app.voice.router import log_credit_usage

live_webrtc_router = APIRouter()
logger = logging.getLogger(__name__)

_INTERACTIONS_BASE = "https://generativelanguage.googleapis.com/v1beta/interactions"

_DEAL_GATE_TOOL_DECL = {
    "type": "function",
    "name": "check_buyer_deal_state",
    "description": (
        "MANDATORY check whenever the salesperson quotes a price, offers a discount, "
        "or asks you to buy/confirm/enroll/close. Returns whether your internal decision "
        "criteria and budget allow agreeing or require pushback."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "rep_utterance": {
                "type": "string",
                "description": "What the salesperson just proposed or asked.",
            }
        },
        "required": ["rep_utterance"],
    },
}


class LiveBootstrapRequest(BaseModel):
    mode_override: Literal["gemini_live_webrtc", "gemini_duplex_webrtc"] | None = None


class LiveToolCallRequest(BaseModel):
    call_id: str = Field(default="", max_length=160)
    name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)


class LiveTurnSyncRequest(BaseModel):
    speaker: Literal["trainee", "customer"]
    transcript: str = Field(min_length=1, max_length=4000)
    interrupted: bool = False
    latency_ms: int = Field(default=0, ge=0, le=120_000)


def _collect_competitors(product: Product | None, state: CustomerWorldState) -> list[str] | None:
    names: list[str] = []
    if product is not None:
        for source in (product.verified_facts_json or {}, product.inferred_assumptions_json or {}):
            if not isinstance(source, dict):
                continue
            for comp in source.get("competitors") or []:
                if isinstance(comp, dict) and comp.get("name"):
                    n = str(comp["name"]).strip()
                    if n and n not in names:
                        names.append(n)
                elif isinstance(comp, str) and comp.strip():
                    n = comp.strip()
                    if n not in names:
                        names.append(n)
    if state.truth.true_competitor_name and state.truth.true_competitor_name not in names:
        names.append(state.truth.true_competitor_name)
    return names or None


def _build_live_buyer_system_instruction(
    state: CustomerWorldState,
    relationship_memory: list[dict] | None,
    opening_greeting: str,
) -> str:
    sanitized = compile_disclosure_policy(
        state,
        current_rep_offer=state.price.lowest_rep_offered_price,
        relationship_memory=relationship_memory,
    )
    base_prompt = SPEAKER_SYSTEM_TEMPLATE.format(
        persona_summary=sanitized.persona_summary,
        self_memory_summary=sanitized.self_memory_summary,
        relationship_memory_summary=sanitized.relationship_memory_summary,
        communication_rules=sanitized.communication_rules,
        current_emotion_and_tone=sanitized.current_emotion_and_tone,
        budget_instruction=sanitized.budget_instruction,
        competitor_claim_instruction=sanitized.competitor_claim_instruction,
        active_objections="; ".join(sanitized.active_objections_to_press) or "None remaining",
        prior_claims="; ".join(sanitized.prior_claims_you_must_not_contradict) or "None yet",
        shared_document_context=sanitized.shared_document_context,
        closing_permission=sanitized.closing_permission,
    )
    live_voice_addendum = (
        "\n\n=== LIVE REAL-TIME PHONE VOICE RULES ===\n"
        f"- You ALREADY picked up the phone and said: {opening_greeting!r}. Wait for the caller or reply naturally to what they say next.\n"
        "- Keep spoken turns short and human (usually 1 short thought or 8-22 words), then stop and let the caller speak.\n"
        "- Whenever the caller quotes a price, offers a discount, or asks to close/enroll/pay, call `check_buyer_deal_state` "
        "with their utterance and strictly obey its `closing_permission` and `budget_instruction` before agreeing to any deal."
    )
    return base_prompt + live_voice_addendum


@live_webrtc_router.post("/{session_id}/live-webrtc/bootstrap")
async def bootstrap_live_webrtc_session(
    session_id: str,
    body: LiveBootstrapRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create a Gemini Live 1 or Duplex 1 interaction and mint a short-lived WebRTC auth_token."""
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is not configured on this server for Live WebRTC.",
        )

    sim_session = await _get_owned_session(db, session_id, current_user)
    if sim_session.status == "completed":
        raise HTTPException(status_code=400, detail="Session has already ended.")

    customer = await db.get(Customer, sim_session.customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer profile not found.")
    world_state = CustomerWorldState.model_validate(customer.world_state_json)

    turns_res = await db.execute(
        select(SessionTurn)
        .where(SessionTurn.session_id == session_id)
        .order_by(SessionTurn.turn_index.asc())
    )
    turns = turns_res.scalars().all()
    opening_greeting = turns[0].transcript if turns else "Haan ji, hello?"

    effective_mode = (
        body.mode_override
        if body and body.mode_override
        else world_state.provider_mode
    )
    is_duplex = effective_mode == "gemini_duplex_webrtc"
    live_model = settings.gemini_duplex_model if is_duplex else settings.gemini_live_model
    lang_spec = get_language_spec(world_state.psych.language_style)
    # Duplex 1 is English-optimized; Live 1 supports 70+ languages incl. regional Indian BCP-47
    lang_code = "en-US" if is_duplex else lang_spec.bcp47
    thinking_level = "low" if is_duplex else "minimal"
    voice_name = "Fola"

    system_instruction = _build_live_buyer_system_instruction(
        state=world_state,
        relationship_memory=customer.relationship_memory_json or [],
        opening_greeting=opening_greeting,
    )

    create_payload: dict[str, Any] = {
        "model": live_model,
        "store": False,
        "system_instruction": system_instruction,
        "tools": [_DEAL_GATE_TOOL_DECL],
        "generation_config": {
            "thinking_level": thinking_level,
            "speech_config": [{"voice": voice_name, "language": lang_code}],
        },
    }

    # If resuming mid-call with prior exchanges beyond Turn 0, seed silent context summary
    if len(turns) > 1:
        recent_summary = " | ".join(
            f"{'Caller' if t.speaker == 'trainee' else 'You'}: {t.transcript[:160]}"
            for t in turns[-6:]
        )
        create_payload["input"] = [
            {
                "type": "text",
                "text": f"Conversation so far on this call: {recent_summary}",
            }
        ]
        create_payload["input_mode"] = "silent"

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }
    client = get_shared_http_client()

    create_resp = await client.post(
        _INTERACTIONS_BASE,
        headers=headers,
        json=create_payload,
        timeout=20.0,
    )
    if create_resp.status_code >= 400:
        err_preview = (create_resp.text or "")[:240]
        logger.warning("Gemini Live create failed (HTTP %d): %s", create_resp.status_code, err_preview)
        status_out = 429 if create_resp.status_code == 429 else 502
        raise HTTPException(
            status_code=status_out,
            detail=f"Gemini Live session creation failed (HTTP {create_resp.status_code}). You can switch to Route B.",
        )

    created = create_resp.json()
    interaction_id = str(created.get("id") or "").strip()
    if not interaction_id:
        raise HTTPException(status_code=502, detail="Gemini Live returned no interaction ID.")

    token_resp = await client.post(
        f"{_INTERACTIONS_BASE}/{interaction_id}/auth_tokens",
        headers=headers,
        json={},
        timeout=15.0,
    )
    if token_resp.status_code >= 400:
        logger.warning("Gemini Live auth_token mint failed (HTTP %d)", token_resp.status_code)
        raise HTTPException(
            status_code=502,
            detail=f"Gemini Live token minting failed (HTTP {token_resp.status_code}).",
        )

    token_data = token_resp.json()
    auth_token = str(token_data.get("auth_token") or "").strip()
    if not auth_token:
        raise HTTPException(status_code=502, detail="Gemini Live returned an empty auth_token.")

    await log_credit_usage(db, "gemini_live", "live_sessions", 1, session_id, user_id=current_user.id)
    await db.commit()

    return {
        "interaction_id": interaction_id,
        "auth_token": auth_token,
        "expires_at": token_data.get("expires_at"),
        "model": live_model,
        "voice": voice_name,
        "language": lang_code,
        "is_duplex": is_duplex,
        "provider_mode": effective_mode,
    }


@live_webrtc_router.post("/{session_id}/live-webrtc/tool-call")
async def handle_live_webrtc_tool_call(
    session_id: str,
    body: LiveToolCallRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Deterministic Information-Barrier gate check invoked by Gemini Live via function_call."""
    sim_session = await _get_owned_session(db, session_id, current_user)
    async with _get_session_lock(session_id):
        customer = await db.get(Customer, sim_session.customer_id)
        product = await db.get(Product, sim_session.product_id)
        if not customer:
            raise HTTPException(status_code=404, detail="Customer profile not found.")

        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        rep_utterance = str((body.arguments or {}).get("rep_utterance") or "").strip()
        competitors = _collect_competitors(product, world_state)

        if rep_utterance:
            signals = parse_sync_turn_signals(
                rep_transcript=rep_utterance,
                product_selling_price=world_state.price.product_selling_price,
                competitor_names=competitors,
            )
            world_state = evaluate_pricing_and_gates(world_state, signals)
            customer.world_state_json = world_state.model_dump()
            await db.commit()
        else:
            signals = SyncTurnSignals()

        sanitized = compile_disclosure_policy(
            world_state,
            current_rep_offer=signals.offered_price,
            relationship_memory=customer.relationship_memory_json or [],
        )

        return {
            "call_id": body.call_id,
            "name": body.name,
            "result": {
                "can_agree_to_buy_now": bool(world_state.psych.can_purchase_gate),
                "must_end_call_now": bool(sanitized.must_end_call_now),
                "closing_permission": sanitized.closing_permission,
                "budget_instruction": sanitized.budget_instruction,
                "remaining_concerns": sanitized.active_objections_to_press[:2],
                "current_emotion": sanitized.current_emotion_and_tone,
            },
        }


@live_webrtc_router.post("/{session_id}/live-webrtc/sync-turn")
async def sync_live_webrtc_turn(
    session_id: str,
    body: LiveTurnSyncRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Persist finalized WebRTC transcripts, enforce pricing/close gates, and run background rubric."""
    sim_session = await _get_owned_session(db, session_id, current_user)
    text = body.transcript.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Empty transcript.")

    doc_status: str | None = None
    doc_detail: dict | None = None
    call_ended = sim_session.status == "completed"
    sessions_mod = sys.modules.get("app.api.sessions")

    async with _get_session_lock(session_id):
        sim_row = await db.get(SimulationSession, session_id)
        customer = await db.get(Customer, sim_session.customer_id)
        product = await db.get(Product, sim_session.product_id)
        if not sim_row or not customer:
            raise HTTPException(status_code=404, detail="Session entities missing.")

        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        max_idx = (
            await db.execute(
                select(func.max(SessionTurn.turn_index)).where(SessionTurn.session_id == session_id)
            )
        ).scalar_one()
        next_idx = (max_idx + 1) if max_idx is not None else 0

        turns_rows = (
            await db.execute(
                select(SessionTurn)
                .where(SessionTurn.session_id == session_id)
                .order_by(SessionTurn.turn_index.asc())
            )
        ).scalars().all()
        history = [
            {"role": "user" if t.speaker == "trainee" else "assistant", "content": t.transcript}
            for t in turns_rows
        ]

        if body.speaker == "trainee":
            competitors = _collect_competitors(product, world_state)
            signals = parse_sync_turn_signals(
                rep_transcript=text,
                product_selling_price=world_state.price.product_selling_price,
                interrupted_customer=body.interrupted,
                competitor_names=competitors,
            )
            world_state = evaluate_pricing_and_gates(world_state, signals)

            rag_fn = getattr(sessions_mod, "_build_session_rag_context", None) if sessions_mod else None
            if rag_fn is not None:
                _, doc_status, citations, summary = await rag_fn(db, session_id, text)
                if doc_status:
                    doc_detail = {"status": doc_status, "summary": summary, "citations": citations}

            snapshot = world_state.model_dump()
            if doc_detail is not None:
                snapshot["_turn_rag"] = doc_detail

            turn_row = SessionTurn(
                session_id=session_id,
                turn_index=next_idx,
                speaker="trainee",
                transcript=text,
                detected_price_offer=signals.offered_price,
                state_snapshot_json=snapshot,
                stt_latency_ms=body.latency_ms,
            )
            db.add(turn_row)
            customer.world_state_json = world_state.model_dump()
            await db.commit()
            history.append({"role": "user", "content": text})
        else:
            safe_reply = _clean_spoken_reply(text, world_state) or text
            _record_spoken_budget_claim(world_state, safe_reply)
            world_state = apply_customer_disconnect_if_spoken(world_state, safe_reply, SyncTurnSignals())
            call_ended = world_state.psych.deal_outcome in (
                "deferred_followup",
                "purchased",
                "hung_up",
                "disqualified_cleanly",
            )
            if call_ended and sim_row.status != "completed":
                sim_row.status = "completed"
                sim_row.final_outcome = world_state.psych.deal_outcome
                sim_row.ended_at = datetime.now(timezone.utc)
                if world_state.psych.deal_outcome == "purchased":
                    sim_row.final_agreed_price = (
                        world_state.price.lowest_rep_offered_price
                        or world_state.price.product_selling_price
                    )

            turn_row = SessionTurn(
                session_id=session_id,
                turn_index=next_idx,
                speaker="customer",
                transcript=safe_reply,
                state_snapshot_json=world_state.model_dump(),
                llm_latency_ms=body.latency_ms,
            )
            db.add(turn_row)
            customer.world_state_json = world_state.model_dump()
            await db.flush()
            cust_turn_id = turn_row.id

            latest_rep = next((t for t in reversed(turns_rows) if t.speaker == "trainee"), None)
            await db.commit()
            if call_ended:
                invalidate_skill_summary_cache(current_user.id)

            bg_fn = getattr(sessions_mod, "_background_rubric_job", None) if sessions_mod else None
            if bg_fn is not None and latest_rep is not None:
                _schedule_rubric_task(
                    session_id,
                    bg_fn(
                        session_id=session_id,
                        customer_id=customer.id,
                        rep_turn_id=latest_rep.id,
                        cust_turn_id=cust_turn_id,
                        judge_state_snapshot=world_state.model_copy(deep=True),
                        rep_transcript=latest_rep.transcript,
                        customer_reply=safe_reply,
                        sync_interrupted=body.interrupted,
                        user_id=current_user.id,
                        is_verbatim_repeat=False,
                    ),
                )
            history.append({"role": "assistant", "content": safe_reply})
            text = safe_reply

        is_duplex = world_state.provider_mode == "gemini_duplex_webrtc"
        brain_tag = "gemini_duplex" if is_duplex else "gemini_live"
        return {
            "turn_index": next_idx,
            "speaker": body.speaker,
            "transcript": text,
            "live_mood_indicator": world_state.psych.current_emotion.replace("_", " "),
            "coach_whisper": compute_coach_whisper(world_state, next_idx, history),
            "doc_verification_status": doc_status,
            "doc_verification_detail": doc_detail,
            "call_ended": call_ended,
            "outcome": world_state.psych.deal_outcome,
            "provider_mode": world_state.provider_mode,
            "actual_providers": {
                "brain": brain_tag,
                "stt": "webrtc_native",
                "tts": "webrtc_native",
            },
        }
