"""Simulation Sessions API: Start Call, Voice/Text Turn Loop, Background Rubric & Debrief."""

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import (
    enforce_sarvam_credit_lock,
    enforce_session_quota,
    enforce_translate_quota,
    enforce_turn_quota,
    get_current_user,
    is_admin_user,
)
from app.config import settings
from app.database import AsyncSessionLocal, get_db
from app.security import onboarding_limiter, session_create_limiter, speculate_limiter, translate_limiter, turn_limiter
from app.engines.coaching_engine import generate_coaching_debrief
from app.engines.dictate_engine import dictate_post_call_note
from app.engines.document_ai import parse_document_with_sarvam
from app.engines.rag_engine import (
    chunk_document_text,
    format_rag_context_for_prompt,
    retrieve_relevant_chunks,
    verify_vocal_claim_against_docs,
)
from app.engines.conversation_engine import (
    SentenceChunker,
    _clean_spoken_reply,
    _record_spoken_budget_claim,
    apply_customer_disconnect_if_spoken,
    evaluate_rubric_delta,
    prepare_fast_speaking_turn,
    run_fast_speaking_turn,
    run_slow_rubric_update,
    sanitize_streamed_chunk,
)
from app.engines.generator_engine import filter_lead_card_for_trainee, generate_customer_world_state
from app.engines.languages import LanguageKey, get_opening_greeting
from app.engines.llm_client import llm_router
from app.engines.offer_parser import SyncTurnSignals
from app.engines.pricing_decision import derive_emotion_from_psych, evaluate_pricing_and_gates
from app.engines.rubric_scorer import apply_bounded_rubric_update
from app.engines.skill_progression import compute_coach_whisper
from app.engines.speculator import speculator
from app.models.domain import CustomerWorldState
from app.models.entities import CoachingDebrief, CreditUsageLedger, Customer, ProactiveEvent, Product, SessionDocument, SessionTurn, SimulationSession, User
from app.prompts.registry import PROMPT_SUITE_VERSION
from app.voice.router import (
    get_provider_used_chars,
    get_user_daily_tts_chars,
    log_credit_usage,
    synthesize_pinned_customer_voice,
    transcribe_trainee_audio,
    translate_for_learner,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
logger = logging.getLogger(__name__)

MAX_AUDIO_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety limit
MAX_SESSION_DOC_BYTES = 10 * 1024 * 1024   # 10 MB safety limit
_UPLOAD_CHUNK_BYTES = 64 * 1024


async def _build_session_rag_context(
    db: AsyncSession, session_id: str, rep_text: str
) -> tuple[str, str | None, list[dict], str]:
    """Load shared session docs, retrieve top matching chunks, and verify spoken claims."""
    res = await db.execute(select(SessionDocument).where(SessionDocument.session_id == session_id))
    doc_rows = list(res.scalars().all())
    if not doc_rows:
        return "", None, [], ""
    docs = [{"filename": d.filename, "chunks": d.chunks_json or []} for d in doc_rows]
    top_chunks = retrieve_relevant_chunks(docs, rep_text, top_k=3)
    verification = verify_vocal_claim_against_docs(rep_text, top_chunks)
    return (
        format_rag_context_for_prompt(verification),
        verification.get("status"),
        list(verification.get("citations") or []),
        str(verification.get("summary") or ""),
    )


def _collect_competitor_names(product: Product | None, state: CustomerWorldState) -> list[str] | None:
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


async def _read_upload_bounded(upload: UploadFile, max_bytes: int = MAX_AUDIO_UPLOAD_BYTES) -> bytes:
    """Stream-read an uploaded file with a strict upper bound to prevent memory exhaustion."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Upload exceeds {max_bytes // (1024 * 1024)} MB limit",
            )
        chunks.append(chunk)
    return b"".join(chunks)

# Per-session asyncio locks & tracked background rubric tasks (keyed by (loop_id, session_id) for test-loop safety)
_session_locks: dict[tuple[int, str], asyncio.Lock] = {}
_pending_rubric_tasks: dict[tuple[int, str], set[asyncio.Task]] = {}


def _lock_key(session_id: str) -> tuple[int, str]:
    return (id(asyncio.get_running_loop()), session_id)


def _get_session_lock(session_id: str) -> asyncio.Lock:
    key = _lock_key(session_id)
    lock = _session_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _session_locks[key] = lock
    return lock


def _schedule_rubric_task(session_id: str, coro) -> asyncio.Task:
    key = _lock_key(session_id)
    task = asyncio.create_task(coro)
    bucket = _pending_rubric_tasks.setdefault(key, set())
    bucket.add(task)

    def _cleanup(done_task: asyncio.Task) -> None:
        tasks = _pending_rubric_tasks.get(key)
        if tasks is not None:
            tasks.discard(done_task)
            if not tasks:
                _pending_rubric_tasks.pop(key, None)

    task.add_done_callback(_cleanup)
    return task


async def _await_pending_rubric_tasks(session_id: str, timeout: float = 8.0) -> None:
    key = _lock_key(session_id)
    pending = list(_pending_rubric_tasks.get(key, set()))
    if not pending:
        return
    try:
        await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning("Timed out waiting %.1fs for pending rubric tasks on session %s", timeout, session_id)


def _cancel_and_cleanup_session_runtime(session_id: str) -> None:
    key = _lock_key(session_id)
    for task in list(_pending_rubric_tasks.pop(key, set())):
        if not task.done():
            task.cancel()
    _session_locks.pop(key, None)


async def shutdown_session_runtime() -> None:
    """Cancel all pending background rubric tasks cleanly on server shutdown."""
    tasks: list[asyncio.Task] = []
    for bucket in list(_pending_rubric_tasks.values()):
        for task in list(bucket):
            if not task.done():
                task.cancel()
                tasks.append(task)
    _pending_rubric_tasks.clear()
    _session_locks.clear()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


class StartSessionRequest(BaseModel):
    product_id: str
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    language_style: LanguageKey = "hinglish"
    lead_info_level: Literal["minimal", "basic", "detailed"] = "basic"
    voice_strategy: Literal["auto", "sarvam", "elevenlabs", "silent_dev"] | None = None
    tts_mode: Literal["quality", "fast"] = "fast"
    archetype_override: str | None = None
    custom_voice_id: str | None = Field(default=None, max_length=120)


class TranslateDebriefRequest(BaseModel):
    target_language_code: str = Field(min_length=2, max_length=12)


class StartFollowUpRequest(BaseModel):
    days_elapsed: int = Field(default=3, ge=1, le=90)
    voice_strategy: Literal["auto", "sarvam", "elevenlabs", "silent_dev"] | None = None
    tts_mode: Literal["quality", "fast"] = "fast"


class StartBranchRequest(BaseModel):
    branch_from_turn_index: int = Field(ge=0)
    voice_strategy: Literal["auto", "sarvam", "elevenlabs", "silent_dev"] | None = None
    tts_mode: Literal["quality", "fast"] = "fast"


def _sanitize_relationship_memory_for_client(raw_memory: list | None) -> list[dict]:
    """Expose only public/non-secret prior-call summaries for the Lead Info rail."""
    result: list[dict] = []
    for item in raw_memory or []:
        if not isinstance(item, dict):
            continue
        result.append(
            {
                "call_number": item.get("call_number", len(result) + 1),
                "days_since_call": item.get("days_since_call", 3),
                "outcome": item.get("outcome", "deferred_followup"),
                "lowest_price_offered": item.get("lowest_price_offered"),
                "summary_text": item.get("summary_text", ""),
            }
        )
    return result


async def _get_owned_session(db: AsyncSession, session_id: str, user: User) -> SimulationSession:
    sim_session = await db.get(SimulationSession, session_id)
    if not sim_session:
        raise HTTPException(status_code=404, detail="Session not found")
    if not is_admin_user(user) and sim_session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    return sim_session


def _effective_voice_strategy(requested: str | None, user: User) -> str | None:
    if is_admin_user(user):
        return requested
    if not settings.limited_allow_voice_api and requested in ("sarvam", "elevenlabs", "auto", None):
        return "silent_dev"
    if not settings.limited_allow_elevenlabs and requested == "elevenlabs":
        return "sarvam" if settings.sarvam_api_key.strip() else "silent_dev"
    return requested


async def _background_rubric_job(
    session_id: str,
    customer_id: str,
    rep_turn_id: str,
    cust_turn_id: str,
    judge_state_snapshot: CustomerWorldState,
    rep_transcript: str,
    customer_reply: str,
    sync_interrupted: bool,
    user_id: str | None = None,
    is_verbatim_repeat: bool = False,
) -> None:
    """Async Slow-Path updater: runs LLM judge OUTSIDE lock (0ms voice latency), merges delta INSIDE lock."""
    try:
        # 1. Slow LLM evaluation outside session lock so concurrent voice turns don't wait on rubric API latency
        if is_verbatim_repeat:
            delta = await evaluate_rubric_delta(
                judge_state_snapshot,
                rep_transcript,
                customer_reply,
                is_verbatim_repeat=True,
            )
        else:
            delta = await evaluate_rubric_delta(judge_state_snapshot, rep_transcript, customer_reply)

        # 2. Acquire per-session lock, reload FRESH DB state, and merge ONLY rubric deltas (zero lost updates!)
        async with _get_session_lock(session_id):
            async with AsyncSessionLocal() as bg_db:
                cust = await bg_db.get(Customer, customer_id)
                rep_turn = await bg_db.get(SessionTurn, rep_turn_id)
                cust_turn = await bg_db.get(SessionTurn, cust_turn_id)
                sim_session = await bg_db.get(SimulationSession, session_id)
                if not cust or not rep_turn or not sim_session:
                    return

                prior_disc_rows = (
                    await bg_db.execute(
                        select(SessionTurn.rubric_tags_json).where(
                            SessionTurn.session_id == session_id,
                            SessionTurn.speaker == "trainee",
                            SessionTurn.turn_index < rep_turn.turn_index,
                        )
                    )
                ).scalars().all()
                prior_discovery_turns = sum(
                    1 for tags in prior_disc_rows if "asked_relevant_discovery_question" in (tags or [])
                )

                fresh_state = CustomerWorldState.model_validate(cust.world_state_json)
                fresh_state = apply_bounded_rubric_update(
                    state=fresh_state,
                    observed_tags=delta.tags,
                    resolved_misconceptions=delta.resolved_misconceptions,
                    new_customer_claim=delta.new_customer_claim,
                    approval_satisfied=delta.approval_satisfied,
                    sync_interrupted=sync_interrupted,
                    new_self_fact=delta.new_self_fact,
                    prior_discovery_turns=prior_discovery_turns,
                )
                fresh_state = evaluate_pricing_and_gates(fresh_state, SyncTurnSignals())

                cust.world_state_json = fresh_state.model_dump()
                rep_turn.rubric_tags_json = delta.tags
                if delta.prism_scores:
                    rep_turn.state_snapshot_json = {
                        **(rep_turn.state_snapshot_json or {}),
                        "_turn_prism": {"provider": delta.provider, "scores": delta.prism_scores},
                    }
                if cust_turn is not None:
                    cust_turn.state_snapshot_json = fresh_state.model_dump()

                if delta.provider != "local_rule_fallback":
                    await log_credit_usage(bg_db, delta.provider, "rubric_turns", 1, session_id, user_id=user_id)
                await bg_db.commit()
    except asyncio.CancelledError:
        return
    except Exception:
        logger.exception("Background rubric job failed for session %s", session_id)


# Bounded 60s TTL cache for Idempotency-Key deduplication on POST /api/sessions
_IDEMPOTENCY_TTL_S = 60.0
_IDEMPOTENCY_MAX_KEYS = 256
_idempotency_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def _get_idempotent_response(user_id: str, key: str | None) -> dict | None:
    if not key:
        return None
    now = time.monotonic()
    # Opportunistic cleanup of expired keys
    expired = [k for k, (exp, _) in _idempotency_cache.items() if exp <= now]
    for k in expired:
        _idempotency_cache.pop(k, None)
    hit = _idempotency_cache.get((user_id, key))
    return hit[1] if hit and hit[0] > now else None


def _store_idempotent_response(user_id: str, key: str | None, payload: dict) -> None:
    if not key:
        return
    if len(_idempotency_cache) >= _IDEMPOTENCY_MAX_KEYS:
        oldest = min(_idempotency_cache.items(), key=lambda item: item[1][0])[0]
        _idempotency_cache.pop(oldest, None)
    _idempotency_cache[(user_id, key)] = (time.monotonic() + _IDEMPOTENCY_TTL_S, payload)


@router.get("")
async def list_simulation_sessions(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Paginated list of simulation sessions owned by the current user."""
    res = await db.execute(
        select(SimulationSession)
        .where(SimulationSession.user_id == current_user.id)
        .order_by(SimulationSession.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = res.scalars().all()
    return [
        {
            "session_id": s.id,
            "product_id": s.product_id,
            "status": s.status,
            "final_outcome": s.final_outcome,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        }
        for s in rows
    ]


@router.post("")
async def start_simulation_session(
    body: StartSessionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    idem_key = (request.headers.get("Idempotency-Key") or "").strip()[:96] or None
    cached = _get_idempotent_response(current_user.id, idem_key)
    if cached is not None:
        return cached
    session_create_limiter.hit_or_raise(f"sess:{current_user.id}")
    await enforce_session_quota(db, current_user)
    user = current_user
    product = await db.get(Product, body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product playbook not found")
    if not is_admin_user(user) and not product.is_builtin_template and product.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Product playbook not found")
    effective_voice = _effective_voice_strategy(body.voice_strategy, user)
    allow_eleven = is_admin_user(user) or settings.limited_allow_elevenlabs

    verified = dict(product.verified_facts_json or {})
    inferred = dict(product.inferred_assumptions_json or {})
    merged_facts = dict(verified)
    if not merged_facts.get("competitors") and inferred.get("competitors"):
        merged_facts["competitors"] = inferred["competitors"]
    combined_misconceptions = list(merged_facts.get("common_misconceptions") or [])
    for m in inferred.get("common_misconceptions") or []:
        if m not in combined_misconceptions:
            combined_misconceptions.append(m)
    if combined_misconceptions:
        merged_facts["common_misconceptions"] = combined_misconceptions

    world_state = generate_customer_world_state(
        product_name=product.name,
        selling_price=product.selling_price,
        verified_facts=merged_facts,
        difficulty=body.difficulty,
        language_style=body.language_style,
        archetype_override=body.archetype_override,
        voice_strategy_override=effective_voice,
        product_category=product.category or "",
        product_description=product.short_description or "",
        target_buyer_summary=product.target_buyer_summary or "",
    )

    custom_vid = (body.custom_voice_id or "").strip()
    if custom_vid:
        if effective_voice != "silent_dev":
            world_state.pinned_voice.provider = "sarvam"
        world_state.pinned_voice.voice_id = custom_vid
        world_state.pinned_voice.voice_label = "Custom Cloned Voice"

    customer = Customer(
        user_id=user.id,
        product_id=product.id,
        full_name=world_state.identity.full_name,
        difficulty=body.difficulty,
        generation_mode="archetype",
        pinned_voice_provider=world_state.pinned_voice.provider,
        pinned_voice_id=world_state.pinned_voice.voice_id,
        world_state_json=world_state.model_dump(),
    )
    db.add(customer)
    await db.flush()

    sim_session = SimulationSession(
        user_id=user.id,
        product_id=product.id,
        customer_id=customer.id,
        channel_type="voice",
        lead_info_level=body.lead_info_level,
        prompt_version=PROMPT_SUITE_VERSION,
        recording_consent_granted=user.voice_recording_consent,
        status="active",
        final_outcome="in_progress",
    )
    db.add(sim_session)
    await db.flush()

    first_name = world_state.identity.full_name.split()[0]
    opening_line = get_opening_greeting(
        world_state.psych.language_style,
        first_name,
        world_state.pinned_voice.gender,
    )

    tts_res = await synthesize_pinned_customer_voice(
        db=db,
        text=opening_line,
        pinned_voice=world_state.pinned_voice,
        emotion=world_state.psych.current_emotion,
        session_id=sim_session.id,
        silent_dev_override=(effective_voice == "silent_dev"),
        user_id=user.id,
        user_tts_char_limit=None if is_admin_user(user) else user.daily_tts_char_limit,
        allow_elevenlabs=allow_eleven,
        tts_mode=body.tts_mode,
    )

    turn0 = SessionTurn(
        session_id=sim_session.id,
        turn_index=0,
        speaker="customer",
        transcript=opening_line,
        state_snapshot_json=world_state.model_dump(),
        tts_latency_ms=tts_res.latency_ms,
    )
    db.add(turn0)
    await db.commit()

    payload = {
        "session_id": sim_session.id,
        "status": sim_session.status,
        "self_memory_active": bool(
            world_state.self_memory.buying_for or world_state.self_memory.current_situation
        ),
        "coach_whisper": compute_coach_whisper(world_state, 0),
        "product": {
            "id": product.id,
            "name": product.name,
            "selling_price": product.selling_price,
            "short_description": product.short_description,
            "verified_facts": product.verified_facts_json,
        },
        "lead_card": filter_lead_card_for_trainee(world_state, body.lead_info_level),
        "pinned_voice": world_state.pinned_voice.model_dump(),
        "opening_turn": {
            "turn_index": 0,
            "speaker": "customer",
            "transcript": opening_line,
            "audio_base64": tts_res.audio_base64,
            "audio_mime_type": tts_res.mime_type,
            "use_browser_speech_fallback": tts_res.use_browser_speech_fallback,
            "tts_latency_ms": tts_res.latency_ms,
        },
    }
    _store_idempotent_response(user.id, idem_key, payload)
    return payload


@router.get("/{session_id}")
async def get_session_state_for_client(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sim_session = await _get_owned_session(db, session_id, current_user)
    customer = await db.get(Customer, sim_session.customer_id)
    product = await db.get(Product, sim_session.product_id)
    if not customer or not product:
        raise HTTPException(status_code=404, detail="Session entities missing")

    world_state = CustomerWorldState.model_validate(customer.world_state_json)
    turns_res = await db.execute(
        select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
    )
    turns = turns_res.scalars().all()

    # CRITICAL: Never expose world_state hidden fields while session is active!
    rel_memory = _sanitize_relationship_memory_for_client(customer.relationship_memory_json)
    is_followup = (not sim_session.is_practice_branch) and len(rel_memory) > 0
    days_elapsed = rel_memory[-1]["days_since_call"] if is_followup else None
    return {
        "session_id": sim_session.id,
        "status": sim_session.status,
        "final_outcome": sim_session.final_outcome,
        "is_practice_branch": sim_session.is_practice_branch,
        "parent_session_id": sim_session.parent_session_id,
        "branch_from_turn_index": sim_session.branch_from_turn_index,
        "call_number": (len(rel_memory) + 1) if not sim_session.is_practice_branch else 1,
        "days_elapsed": days_elapsed,
        "relationship_memory": rel_memory,
        "self_memory_active": bool(world_state.self_memory.buying_for or world_state.self_memory.current_situation),
        "product": {
            "id": product.id,
            "name": product.name,
            "selling_price": product.selling_price,
            "short_description": product.short_description,
            "verified_facts": product.verified_facts_json,
        },
        "lead_card": filter_lead_card_for_trainee(world_state, sim_session.lead_info_level),
        "pinned_voice": world_state.pinned_voice.model_dump(),
        "live_mood_indicator": world_state.psych.current_emotion.replace("_", " "),
        "turns": [
            (
                {
                    "turn_index": t.turn_index,
                    "speaker": t.speaker,
                    "transcript": t.transcript,
                    "stt_latency_ms": t.stt_latency_ms,
                    "llm_latency_ms": t.llm_latency_ms,
                    "tts_latency_ms": t.tts_latency_ms,
                    "rubric_tags": list(t.rubric_tags_json or []),
                    "detected_price_offer": t.detected_price_offer,
                    "doc_verification_status": (
                        ((t.state_snapshot_json or {}).get("_turn_rag") or {}).get("status")
                        if isinstance((t.state_snapshot_json or {}).get("_turn_rag"), dict)
                        else None
                    ),
                    "doc_verification_detail": (
                        (t.state_snapshot_json or {}).get("_turn_rag")
                        if isinstance((t.state_snapshot_json or {}).get("_turn_rag"), dict)
                        else None
                    ),
                    **(
                        {
                            "prism_scores": ((t.state_snapshot_json or {}).get("_turn_prism") or {}).get("scores")
                        }
                        if sim_session.status == "completed"
                        and isinstance((t.state_snapshot_json or {}).get("_turn_prism"), dict)
                        and ((t.state_snapshot_json or {}).get("_turn_prism") or {}).get("scores")
                        else {}
                    ),
                }
                if t.speaker == "trainee"
                else {
                    "turn_index": t.turn_index,
                    "speaker": t.speaker,
                    "transcript": t.transcript,
                    "stt_latency_ms": t.stt_latency_ms,
                    "llm_latency_ms": t.llm_latency_ms,
                    "tts_latency_ms": t.tts_latency_ms,
                }
            )
            for t in turns
        ],
    }


@router.post("/{session_id}/turn")
async def process_conversation_turn(
    session_id: str,
    transcript: str | None = Form(default=None),
    interrupted_customer: bool = Form(default=False),
    customer_interrupted_trainee: bool = Form(default=False),
    silent_dev: bool = Form(default=False),
    sync_rubric_for_test: bool = Form(default=False),
    tts_mode: str = Form(default="quality"),
    audio_file: UploadFile | None = File(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    turn_limiter.hit_or_raise(f"turn:{current_user.id}")
    if settings.is_production and not is_admin_user(current_user):
        sync_rubric_for_test = False
    if not is_admin_user(current_user) and not settings.limited_allow_voice_api:
        silent_dev = True
    allow_eleven = is_admin_user(current_user) or settings.limited_allow_elevenlabs
    user_tts_limit = None if is_admin_user(current_user) else current_user.daily_tts_char_limit
    if customer_interrupted_trainee:
        interrupted_customer = False
    raw_audio_bytes: bytes | None = None
    audio_filename = "turn.webm"
    if not (transcript or "").strip() and audio_file is not None:
        raw_audio_bytes = await _read_upload_bounded(audio_file)
        audio_filename = audio_file.filename or "turn.webm"
        if not raw_audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio upload")

    # Validate existence & ownership BEFORE allocating an entry in _session_locks (prevents memory DoS)
    await _get_owned_session(db, session_id, current_user)
    async with _get_session_lock(session_id):
        db.expire_all()
        await db.refresh(current_user)
        sim_session = await _get_owned_session(db, session_id, current_user)
        await enforce_turn_quota(db, current_user)
        if sim_session.status == "completed":
            raise HTTPException(status_code=400, detail="Session has already ended")

        customer = await db.get(Customer, sim_session.customer_id)
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found")

        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        product_row = await db.get(Product, sim_session.product_id)
        competitor_names = _collect_competitor_names(product_row, world_state)

        # 1. Obtain trainee transcript (either direct text/browser-STT or server audio upload)
        stt_ms = 0
        rep_text = (transcript or "").strip()
        if not rep_text and raw_audio_bytes is not None:
            try:
                keyterms = [product_row.name] if product_row and product_row.name else []
                for cname in competitor_names or []:
                    if cname not in keyterms:
                        keyterms.append(cname)
                stt_res = await transcribe_trainee_audio(
                    db=db,
                    audio_bytes=raw_audio_bytes,
                    filename=audio_filename,
                    language_hint=world_state.psych.language_style,
                    session_id=session_id,
                    keyterms=keyterms or None,
                    user_id=current_user.id,
                )
            except RuntimeError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            rep_text = stt_res.transcript
            stt_ms = stt_res.latency_ms
            logger.info(
                "STT result: bytes=%d file=%s ms=%d transcript=%r",
                len(raw_audio_bytes),
                audio_filename,
                stt_ms,
                rep_text,
            )

        if not rep_text:
            raise HTTPException(status_code=400, detail="No speech or text detected in turn")

        # 2. Load prior conversation history (strictly monotonic turn_index under session lock)
        turns_res = await db.execute(
            select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
        )
        prior_turns = turns_res.scalars().all()
        next_idx = (prior_turns[-1].turn_index + 1) if prior_turns else 0
        history = [
            {"role": "user" if t.speaker == "trainee" else "assistant", "content": t.transcript}
            for t in prior_turns
        ]

        # 3. Synchronous Pre-Speech Gate + In-Call RAG Verification + Sanitized Character Speaking LLM
        rag_context, doc_verification_status, doc_citations, doc_summary = await _build_session_rag_context(
            db, session_id, rep_text
        )
        doc_verification_detail = (
            {
                "status": doc_verification_status,
                "summary": doc_summary,
                "citations": doc_citations,
            }
            if doc_verification_status
            else None
        )
        fast_res = await run_fast_speaking_turn(
            state=world_state,
            conversation_history=history,
            rep_transcript=rep_text,
            interrupted_customer=interrupted_customer,
            relationship_memory=customer.relationship_memory_json or [],
            customer_interrupted_trainee=customer_interrupted_trainee,
            session_affinity=session_id,
            shared_document_context=rag_context,
            competitor_names=competitor_names,
        )
        world_state = fast_res.updated_state
        await log_credit_usage(db, fast_res.llm_provider, "turns", 1, session_id, user_id=current_user.id)

        # 4. Synthesize Pinned Customer Voice
        tts_res = await synthesize_pinned_customer_voice(
            db=db,
            text=fast_res.customer_reply,
            pinned_voice=world_state.pinned_voice,
            emotion=world_state.psych.current_emotion,
            session_id=session_id,
            silent_dev_override=silent_dev,
            user_id=current_user.id,
            user_tts_char_limit=user_tts_limit,
            allow_elevenlabs=allow_eleven,
            tts_mode="fast" if tts_mode == "fast" else "quality",
        )

        rep_snapshot = world_state.model_dump()
        if doc_verification_detail is not None:
            rep_snapshot["_turn_rag"] = doc_verification_detail

        rep_turn = SessionTurn(
            session_id=session_id,
            turn_index=next_idx,
            speaker="trainee",
            transcript=rep_text,
            detected_price_offer=fast_res.sync_signals.offered_price,
            state_snapshot_json=rep_snapshot,
            stt_latency_ms=stt_ms,
        )
        cust_turn = SessionTurn(
            session_id=session_id,
            turn_index=next_idx + 1,
            speaker="customer",
            transcript=fast_res.customer_reply,
            state_snapshot_json=world_state.model_dump(),
            llm_latency_ms=fast_res.llm_latency_ms,
            tts_latency_ms=tts_res.latency_ms,
        )
        db.add_all([rep_turn, cust_turn])
        await db.flush()

        # Auto-close call if customer bought, hung up autonomously, or was cleanly disqualified
        call_ended = world_state.psych.deal_outcome in ("purchased", "hung_up", "disqualified_cleanly")
        if call_ended:
            sim_session.status = "completed"
            sim_session.final_outcome = world_state.psych.deal_outcome
            sim_session.ended_at = datetime.now(timezone.utc)
            if world_state.psych.deal_outcome == "purchased":
                sim_session.final_agreed_price = (
                    fast_res.sync_signals.offered_price
                    or world_state.price.lowest_rep_offered_price
                    or world_state.price.product_selling_price
                )

        if sync_rubric_for_test:
            prior_discovery_count = sum(
                1
                for pt in prior_turns
                if pt.speaker == "trainee"
                and "asked_relevant_discovery_question" in (pt.rubric_tags_json or [])
            )
            world_state, tags = await run_slow_rubric_update(
                world_state,
                rep_text,
                fast_res.customer_reply,
                sync_interrupted=interrupted_customer,
                prior_discovery_turns=prior_discovery_count,
            )
            rep_turn.rubric_tags_json = tags
            cust_turn.state_snapshot_json = world_state.model_dump()

        customer.world_state_json = world_state.model_dump()
        await db.commit()

        if not sync_rubric_for_test:
            _schedule_rubric_task(
                session_id,
                _background_rubric_job(
                    session_id=session_id,
                    customer_id=customer.id,
                    rep_turn_id=rep_turn.id,
                    cust_turn_id=cust_turn.id,
                    judge_state_snapshot=world_state.model_copy(deep=True),
                    rep_transcript=rep_text,
                    customer_reply=fast_res.customer_reply,
                    sync_interrupted=interrupted_customer,
                    user_id=current_user.id,
                    is_verbatim_repeat=(fast_res.sync_signals.consecutive_repeat_count >= 1),
                ),
            )

        is_fallback = fast_res.llm_provider == "local_rule_fallback"
        return {
            "trainee_turn": {
                "turn_index": next_idx,
                "transcript": rep_text,
                "detected_price_offer": fast_res.sync_signals.offered_price,
                "stt_latency_ms": stt_ms,
            },
            "customer_turn": {
                "turn_index": next_idx + 1,
                "transcript": fast_res.customer_reply,
                "audio_base64": tts_res.audio_base64,
                "audio_mime_type": tts_res.mime_type,
                "use_browser_speech_fallback": tts_res.use_browser_speech_fallback,
                "voice_provider_used": tts_res.provider,
                "pinned_voice_id": world_state.pinned_voice.voice_id,
                "llm_provider": fast_res.llm_provider,
                "is_fallback": is_fallback,
                "llm_latency_ms": fast_res.llm_latency_ms,
                "tts_latency_ms": tts_res.latency_ms,
                "total_turn_latency_ms": stt_ms + fast_res.llm_latency_ms + tts_res.latency_ms,
            },
            "llm_provider": fast_res.llm_provider,
            "is_fallback": is_fallback,
            "live_mood_indicator": world_state.psych.current_emotion.replace("_", " "),
            "coach_whisper": compute_coach_whisper(world_state, next_idx + 1),
            "customer_interrupted_trainee": customer_interrupted_trainee,
            "doc_verification_status": doc_verification_status,
            "doc_verification_detail": doc_verification_detail,
            "call_ended": call_ended,
            "outcome": world_state.psych.deal_outcome,
        }


def _sse_event(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/{session_id}/turn/speculate")
async def speculate_conversation_turn(
    session_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    ChatGPT Voice Mode-style input chunking & speculative LLM pre-warming.
    Accepts JSON or FormData (`utterance_id`, `partial_transcript`, `is_micro_pause`, optional `audio_file`).
    STRICTLY 0 TTS synthesis and 0 DB mutations during speculation.
    """
    content_type = (request.headers.get("content-type") or "").lower()
    speculate_limiter.hit_or_raise(f"spec:{current_user.id}")
    await enforce_turn_quota(db, current_user)
    utterance_id = ""
    partial_transcript: str | None = None
    is_micro_pause = False
    replace_rolling = False
    raw_audio_bytes: bytes | None = None
    audio_filename = "chunk.webm"

    if "application/json" in content_type:
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Invalid JSON payload")
        utterance_id = str(body.get("utterance_id") or "").strip()
        raw_pt = body.get("partial_transcript")
        partial_transcript = str(raw_pt) if raw_pt is not None else None
        is_micro_pause = bool(body.get("is_micro_pause", False))
        replace_rolling = bool(body.get("replace_rolling", False))
    else:
        form = await request.form()
        utterance_id = str(form.get("utterance_id") or "").strip()
        raw_pt = form.get("partial_transcript")
        partial_transcript = str(raw_pt) if raw_pt is not None else None
        raw_mp = str(form.get("is_micro_pause") or "").strip().lower()
        is_micro_pause = raw_mp in ("true", "1", "yes", "on")
        raw_rr = str(form.get("replace_rolling") or "").strip().lower()
        replace_rolling = raw_rr in ("true", "1", "yes", "on")
        upload = form.get("audio_file")
        if upload is not None and hasattr(upload, "read"):
            raw_audio_bytes = await _read_upload_bounded(upload)
            audio_filename = getattr(upload, "filename", None) or "chunk.webm"

    if not utterance_id:
        raise HTTPException(status_code=400, detail="utterance_id is required")

    # Fast read-only validation of session + state (no DB writes!)
    sim_session = await _get_owned_session(db, session_id, current_user)
    if sim_session.status == "completed":
        raise HTTPException(status_code=400, detail="Session has already ended")

    customer = await db.get(Customer, sim_session.customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    world_state = CustomerWorldState.model_validate(customer.world_state_json)

    # Optional rolling server-STT chunk transcription (appended to in-memory rolling buffer)
    appended_stt: str | None = None
    if raw_audio_bytes:
        try:
            async with AsyncSessionLocal() as stt_db:
                stt_res = await transcribe_trainee_audio(
                    db=stt_db,
                    audio_bytes=raw_audio_bytes,
                    filename=audio_filename,
                    language_hint=world_state.psych.language_style,
                    session_id=session_id,
                    user_id=current_user.id,
                )
                await stt_db.commit()
            appended_stt = stt_res.transcript
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    if raw_audio_bytes and replace_rolling and appended_stt is not None:
        rolling = speculator.update_rolling_transcript(
            session_id=session_id,
            utterance_id=utterance_id,
            partial_transcript=appended_stt,
            appended_chunk=None,
        )
    else:
        rolling = speculator.update_rolling_transcript(
            session_id=session_id,
            utterance_id=utterance_id,
            partial_transcript=partial_transcript,
            appended_chunk=appended_stt,
        )

    if is_micro_pause and len(rolling.split()) >= 4:
        turns_res = await db.execute(
            select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
        )
        prior_turns = turns_res.scalars().all()
        history = [
            {"role": "user" if t.speaker == "trainee" else "assistant", "content": t.transcript}
            for t in prior_turns
        ]
        rel_memory = list(customer.relationship_memory_json or [])
        product_row = await db.get(Product, sim_session.product_id)
        spec_state, spec_signals, system_prompt, recent_msgs = prepare_fast_speaking_turn(
            state=world_state.model_copy(deep=True),
            conversation_history=history,
            rep_transcript=rolling,
            interrupted_customer=False,
            relationship_memory=rel_memory,
            competitor_names=_collect_competitor_names(product_row, world_state),
        )
        speculator.start_speculation(
            session_id=session_id,
            utterance_id=utterance_id,
            transcript=rolling,
            updated_state=spec_state,
            sync_signals=spec_signals,
            system_prompt=system_prompt,
            recent_msgs=recent_msgs,
        )
        return {
            "status": "prewarming",
            "utterance_id": utterance_id,
            "rolling_transcript": rolling,
        }

    return {
        "status": "buffered",
        "utterance_id": utterance_id,
        "rolling_transcript": rolling,
    }


@router.post("/{session_id}/turn/stream")
async def process_conversation_turn_stream(
    session_id: str,
    transcript: str | None = Form(default=None),
    utterance_id: str | None = Form(default=None),
    interrupted_customer: bool = Form(default=False),
    customer_interrupted_trainee: bool = Form(default=False),
    silent_dev: bool = Form(default=False),
    sync_rubric_for_test: bool = Form(default=False),
    tts_mode: str = Form(default="quality"),
    audio_file: UploadFile | None = File(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """SSE streaming turn endpoint: attaches to speculative pre-warmed LLM stream if HIT, else streams fresh."""
    turn_limiter.hit_or_raise(f"turn:{current_user.id}")
    if settings.is_production and not is_admin_user(current_user):
        sync_rubric_for_test = False
    if not is_admin_user(current_user) and not settings.limited_allow_voice_api:
        silent_dev = True
    allow_eleven = is_admin_user(current_user) or settings.limited_allow_elevenlabs
    user_tts_limit = None if is_admin_user(current_user) else current_user.daily_tts_char_limit
    user_id_str = current_user.id
    if customer_interrupted_trainee:
        interrupted_customer = False
    raw_audio_bytes: bytes | None = None
    audio_filename = "turn.webm"
    if not (transcript or "").strip() and audio_file is not None:
        raw_audio_bytes = await _read_upload_bounded(audio_file)
        audio_filename = audio_file.filename or "turn.webm"
        if not raw_audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio upload")

    # Validate existence & ownership BEFORE allocating an entry in _session_locks (prevents memory DoS)
    await _get_owned_session(db, session_id, current_user)
    # Phase A: Fast DB validation + read under session lock (~2ms; NO network I/O inside lock!)
    async with _get_session_lock(session_id):
        db.expire_all()
        await db.refresh(current_user)
        sim_session = await _get_owned_session(db, session_id, current_user)
        await enforce_turn_quota(db, current_user)
        if sim_session.status == "completed":
            raise HTTPException(status_code=400, detail="Session has already ended")

        customer = await db.get(Customer, sim_session.customer_id)
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found")

        customer_id = customer.id
        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        rel_memory = list(customer.relationship_memory_json or [])
        product_row = await db.get(Product, sim_session.product_id)
        product_name = product_row.name if product_row and product_row.name else ""
        competitor_names = _collect_competitor_names(product_row, world_state)

        base_user_tts_chars = (
            await get_user_daily_tts_chars(db, user_id_str)
            if (not silent_dev and user_tts_limit is not None)
            else None
        )
        pinned_provider = world_state.pinned_voice.provider
        base_provider_chars = (
            await get_provider_used_chars(db, pinned_provider)
            if (not silent_dev and pinned_provider in ("sarvam", "elevenlabs"))
            else 0
        )

        turns_res = await db.execute(
            select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
        )
        prior_turns = turns_res.scalars().all()
        next_idx = (prior_turns[-1].turn_index + 1) if prior_turns else 0
        history = [
            {"role": "user" if t.speaker == "trainee" else "assistant", "content": t.transcript}
            for t in prior_turns
        ]

    # Obtain final trainee transcript: explicit transcript > uploaded final audio STT > rolling speculative buffer
    stt_ms = 0
    rep_text = (transcript or "").strip()
    if not rep_text and raw_audio_bytes is not None:
        try:
            async with AsyncSessionLocal() as stt_db:
                keyterms = [product_name] if product_name else []
                for cname in competitor_names or []:
                    if cname not in keyterms:
                        keyterms.append(cname)
                stt_res = await transcribe_trainee_audio(
                    db=stt_db,
                    audio_bytes=raw_audio_bytes,
                    filename=audio_filename,
                    language_hint=world_state.psych.language_style,
                    session_id=session_id,
                    keyterms=keyterms or None,
                    user_id=user_id_str,
                )
                await stt_db.commit()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        rep_text = stt_res.transcript
        stt_ms = stt_res.latency_ms
        logger.info(
            "STT result: bytes=%d file=%s ms=%d transcript=%r",
            len(raw_audio_bytes),
            audio_filename,
            stt_ms,
            rep_text,
        )
    if not rep_text and utterance_id:
        rep_text = (speculator.get_rolling_transcript(session_id, utterance_id) or "").strip()

    if not rep_text:
        raise HTTPException(status_code=400, detail="No speech or text detected in turn")

    # Check in-call shared documents (RAG) — if docs are attached, bypass stale speculation so buyer checks live docs!
    rag_context, doc_verification_status, doc_citations, doc_summary = await _build_session_rag_context(
        db, session_id, rep_text
    )
    doc_verification_detail = (
        {
            "status": doc_verification_status,
            "summary": doc_summary,
            "citations": doc_citations,
        }
        if doc_verification_status
        else None
    )

    # Check if we have a matching pre-warmed speculative LLM stream (unless barge-in or RAG doc is active!)
    matched_slot = (
        None
        if (interrupted_customer or customer_interrupted_trainee or rag_context)
        else speculator.claim_matching_slot(session_id, rep_text, utterance_id=utterance_id)
    )
    speculative_hit = matched_slot is not None
    if interrupted_customer or customer_interrupted_trainee or rag_context:
        speculator.clear_session(session_id)

    if matched_slot is not None:
        world_state = matched_slot.updated_state
        sync_signals = matched_slot.sync_signals
        system_prompt = ""
        recent_msgs = []
    else:
        world_state, sync_signals, system_prompt, recent_msgs = prepare_fast_speaking_turn(
            state=world_state,
            conversation_history=history,
            rep_transcript=rep_text,
            interrupted_customer=interrupted_customer,
            relationship_memory=rel_memory,
            customer_interrupted_trainee=customer_interrupted_trainee,
            shared_document_context=rag_context,
            competitor_names=competitor_names,
        )

    async def event_generator():
        turn_start = time.perf_counter()

        # 1. Immediately emit trainee_turn so UI reconciles optimistic bubble at ~5ms
        yield _sse_event(
            "trainee_turn",
            {
                "turn_index": next_idx,
                "transcript": rep_text,
                "detected_price_offer": sync_signals.offered_price,
                "stt_latency_ms": stt_ms,
            },
        )

        # 2. Stream LLM tokens (from pre-warmed slot OR live stream) + parallel ordered TTS chunks OUTSIDE lock!
        safe_tts_mode = "fast" if tts_mode == "fast" else "quality"
        chunker = SentenceChunker(clause_min_words=10 if safe_tts_mode == "quality" else 5)
        raw_parts: list[str] = []
        sanitized_chunks: list[str] = []
        provider_used = "local_rule_fallback"
        chunk_index = 0
        ttfa_ms: int | None = None
        total_tts_ms = 0
        voice_provider_used = "browser_fallback"
        leak_aborted = False
        pending_tts_tasks: list[asyncio.Task] = []
        tts_offset_lock = asyncio.Lock()
        chunk_user_offset = 0
        chunk_provider_offset = 0
        billed_tts_by_provider: dict[str, int] = {}

        async def _synth_chunk(c_idx: int, safe_chunk: str):
            nonlocal ttfa_ms, total_tts_ms, voice_provider_used, chunk_user_offset, chunk_provider_offset
            async with tts_offset_lock:
                eff_user_chars = (
                    (base_user_tts_chars + chunk_user_offset)
                    if base_user_tts_chars is not None
                    else None
                )
                eff_prov_chars = (
                    (base_provider_chars + chunk_provider_offset)
                    if base_provider_chars is not None
                    else None
                )
                chunk_user_offset += len(safe_chunk)
                chunk_provider_offset += len(safe_chunk)

            tts_res = await synthesize_pinned_customer_voice(
                db=None,
                text=safe_chunk,
                pinned_voice=world_state.pinned_voice,
                emotion=world_state.psych.current_emotion,
                session_id=session_id,
                silent_dev_override=silent_dev,
                user_id=user_id_str,
                user_tts_char_limit=user_tts_limit,
                allow_elevenlabs=allow_eleven,
                tts_mode=safe_tts_mode,
                allow_sound_tags=(c_idx == 0),
                skip_credit_log=True,
                precomputed_user_tts_chars=eff_user_chars,
                precomputed_provider_chars=eff_prov_chars,
            )
            async with tts_offset_lock:
                total_tts_ms += tts_res.latency_ms
                voice_provider_used = tts_res.provider
                if ttfa_ms is None:
                    ttfa_ms = int((time.perf_counter() - turn_start) * 1000)
                if tts_res.characters_billed > 0:
                    billed_tts_by_provider[tts_res.provider] = (
                        billed_tts_by_provider.get(tts_res.provider, 0) + tts_res.characters_billed
                    )
            payload = {
                "chunk_index": c_idx,
                "text": safe_chunk,
                "audio_base64": tts_res.audio_base64,
                "audio_mime_type": tts_res.mime_type,
                "use_browser_speech_fallback": tts_res.use_browser_speech_fallback,
                "voice_provider_used": tts_res.provider,
                "tts_latency_ms": tts_res.latency_ms,
            }
            return _sse_event("audio_chunk", payload)

        def _schedule_chunk(raw_chunk: str) -> None:
            nonlocal chunk_index, leak_aborted
            sanitized_tail = " ".join(sanitized_chunks)[-60:] if sanitized_chunks else ""
            safe_chunk, leaked = sanitize_streamed_chunk(
                raw_chunk,
                world_state,
                is_first_chunk=(chunk_index == 0),
                tail_context=sanitized_tail,
            )
            if not safe_chunk:
                return
            if leaked:
                leak_aborted = True
            sanitized_chunks.append(safe_chunk)
            c_idx = chunk_index
            chunk_index += 1
            pending_tts_tasks.append(asyncio.create_task(_synth_chunk(c_idx, safe_chunk)))

        llm_start = time.perf_counter()
        token_stream = (
            matched_slot.iter_tokens()
            if matched_slot is not None
            else llm_router.generate_stream(
                system_prompt=system_prompt,
                messages=recent_msgs,
                max_tokens=180,
                temperature=0.78,
                session_affinity=session_id,
            )
        )
        try:
            async for delta, prov in token_stream:
                provider_used = prov
                if leak_aborted:
                    break
                raw_parts.append(delta)
                yield _sse_event("text_delta", {"delta": delta})

                for flushed in chunker.feed(delta):
                    _schedule_chunk(flushed)
                    if leak_aborted:
                        break

                while pending_tts_tasks and pending_tts_tasks[0].done():
                    evt = await pending_tts_tasks.pop(0)
                    if evt:
                        yield evt

            if not leak_aborted:
                trailing = chunker.flush()
                if trailing:
                    _schedule_chunk(trailing)

            while pending_tts_tasks:
                evt = await pending_tts_tasks.pop(0)
                if evt:
                    yield evt
        finally:
            for t in pending_tts_tasks:
                if not t.done():
                    t.cancel()

        llm_ms = int((time.perf_counter() - llm_start) * 1000)

        # Assemble final sanitized reply (preserve already-spoken safe prefix on leak abort!)
        if leak_aborted and sanitized_chunks:
            final_reply = _clean_spoken_reply(" ".join(sanitized_chunks), world_state)
        elif sanitized_chunks:
            final_reply = _clean_spoken_reply(" ".join(sanitized_chunks), world_state)
        else:
            final_reply = _clean_spoken_reply("".join(raw_parts), world_state)
            _schedule_chunk(final_reply)
            while pending_tts_tasks:
                evt = await pending_tts_tasks.pop(0)
                if evt:
                    yield evt

        _record_spoken_budget_claim(world_state, final_reply)
        if ttfa_ms is None:
            ttfa_ms = int((time.perf_counter() - turn_start) * 1000)

        # 3. Phase C: Fast DB persistence under session lock (~3ms) — reload FRESH state so overlapping
        #    Turn N-1 background rubric deltas are NEVER lost and turn_index stays strictly monotonic!
        persisted_rep_idx = next_idx
        persisted_cust_idx = next_idx + 1
        call_ended = False
        final_state = world_state
        rep_turn_id = ""
        cust_turn_id = ""

        async with _get_session_lock(session_id):
            async with AsyncSessionLocal() as write_db:
                sim_row = await write_db.get(SimulationSession, session_id)
                cust_row = await write_db.get(Customer, customer_id)
                if not sim_row or not cust_row or sim_row.status == "completed":
                    return

                # Reload latest committed state (preserves Turn N-1 rubric updates!) and apply this turn's sync signals
                fresh_state = CustomerWorldState.model_validate(cust_row.world_state_json)
                fresh_state = evaluate_pricing_and_gates(fresh_state, sync_signals)
                _record_spoken_budget_claim(fresh_state, final_reply)
                fresh_state = apply_customer_disconnect_if_spoken(fresh_state, final_reply, sync_signals)
                call_ended = fresh_state.psych.deal_outcome in ("purchased", "hung_up", "disqualified_cleanly")

                # Re-query max turn_index inside lock so concurrent streams can NEVER collide on turn_index
                max_idx = (
                    await write_db.execute(
                        select(func.max(SessionTurn.turn_index)).where(SessionTurn.session_id == session_id)
                    )
                ).scalar_one()
                persisted_rep_idx = (max_idx + 1) if max_idx is not None else 0
                persisted_cust_idx = persisted_rep_idx + 1

                rep_snapshot = fresh_state.model_dump()
                if doc_verification_detail is not None:
                    rep_snapshot["_turn_rag"] = doc_verification_detail

                rep_turn = SessionTurn(
                    session_id=session_id,
                    turn_index=persisted_rep_idx,
                    speaker="trainee",
                    transcript=rep_text,
                    detected_price_offer=sync_signals.offered_price,
                    state_snapshot_json=rep_snapshot,
                    stt_latency_ms=stt_ms,
                )
                cust_turn = SessionTurn(
                    session_id=session_id,
                    turn_index=persisted_cust_idx,
                    speaker="customer",
                    transcript=final_reply,
                    state_snapshot_json=fresh_state.model_dump(),
                    llm_latency_ms=llm_ms,
                    tts_latency_ms=total_tts_ms,
                )
                write_db.add_all([rep_turn, cust_turn])
                await write_db.flush()
                await log_credit_usage(write_db, provider_used, "turns", 1, session_id, user_id=user_id_str)
                for tts_prov, tts_chars in billed_tts_by_provider.items():
                    if tts_chars > 0:
                        await log_credit_usage(
                            write_db, tts_prov, "characters", tts_chars, session_id, user_id=user_id_str
                        )

                if call_ended:
                    sim_row.status = "completed"
                    sim_row.final_outcome = fresh_state.psych.deal_outcome
                    sim_row.ended_at = datetime.now(timezone.utc)
                    if fresh_state.psych.deal_outcome == "purchased":
                        sim_row.final_agreed_price = (
                            sync_signals.offered_price
                            or fresh_state.price.lowest_rep_offered_price
                            or fresh_state.price.product_selling_price
                        )

                final_state = fresh_state
                if sync_rubric_for_test:
                    prior_disc_rows = (
                        await write_db.execute(
                            select(SessionTurn.rubric_tags_json).where(
                                SessionTurn.session_id == session_id,
                                SessionTurn.speaker == "trainee",
                                SessionTurn.turn_index < persisted_rep_idx,
                            )
                        )
                    ).scalars().all()
                    prior_discovery_count = sum(
                        1 for tags in prior_disc_rows if "asked_relevant_discovery_question" in (tags or [])
                    )
                    final_state, tags = await run_slow_rubric_update(
                        fresh_state,
                        rep_text,
                        final_reply,
                        sync_interrupted=interrupted_customer,
                        prior_discovery_turns=prior_discovery_count,
                    )
                    rep_turn.rubric_tags_json = tags
                    cust_turn.state_snapshot_json = final_state.model_dump()

                cust_row.world_state_json = final_state.model_dump()
                rep_turn_id = rep_turn.id
                cust_turn_id = cust_turn.id
                await write_db.commit()

        if not sync_rubric_for_test:
            _schedule_rubric_task(
                session_id,
                _background_rubric_job(
                    session_id=session_id,
                    customer_id=customer_id,
                    rep_turn_id=rep_turn_id,
                    cust_turn_id=cust_turn_id,
                    judge_state_snapshot=final_state.model_copy(deep=True),
                    rep_transcript=rep_text,
                    customer_reply=final_reply,
                    sync_interrupted=interrupted_customer,
                    user_id=user_id_str,
                    is_verbatim_repeat=(sync_signals.consecutive_repeat_count >= 1),
                ),
            )

        is_fallback = provider_used == "local_rule_fallback"
        total_ms = stt_ms + int((time.perf_counter() - turn_start) * 1000)
        yield _sse_event(
            "done",
            {
                "trainee_turn_index": persisted_rep_idx,
                "customer_turn": {
                    "turn_index": persisted_cust_idx,
                    "transcript": final_reply,
                    "llm_latency_ms": llm_ms,
                    "ttfa_ms": ttfa_ms,
                    "tts_latency_ms": total_tts_ms,
                    "total_turn_latency_ms": total_ms,
                    "voice_provider_used": voice_provider_used,
                    "pinned_voice_id": final_state.pinned_voice.voice_id,
                },
                "live_mood_indicator": final_state.psych.current_emotion.replace("_", " "),
                "coach_whisper": compute_coach_whisper(final_state, persisted_cust_idx),
                "customer_interrupted_trainee": customer_interrupted_trainee,
                "doc_verification_status": doc_verification_status,
                "doc_verification_detail": doc_verification_detail,
                "call_ended": call_ended,
                "outcome": final_state.psych.deal_outcome,
                "llm_provider": provider_used,
                "is_fallback": is_fallback,
                "speculative_hit": speculative_hit,
            },
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{session_id}/end")
async def end_session_and_build_debrief(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _get_owned_session(db, session_id, current_user)
    # Await any in-flight background rubric tasks cleanly before building debrief (no 50ms guesswork!)
    speculator.clear_session(session_id)
    await _await_pending_rubric_tasks(session_id)

    # Phase A: Check existing debrief and capture snapshot under session lock (release lock during LLM call!)
    async with _get_session_lock(session_id):
        db.expire_all()
        await db.refresh(current_user)
        sim_session = await _get_owned_session(db, session_id, current_user)

        existing_res = await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
        existing = existing_res.scalar_one_or_none()
        if existing:
            return existing.report_json

        customer = await db.get(Customer, sim_session.customer_id)
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found")

        await db.refresh(customer)
        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        if sim_session.status != "completed":
            sim_session.status = "completed"
            if world_state.psych.deal_outcome == "in_progress":
                world_state.psych.deal_outcome = "deferred_followup"
                customer.world_state_json = world_state.model_dump()
            sim_session.final_outcome = world_state.psych.deal_outcome
            sim_session.ended_at = datetime.now(timezone.utc)
            await db.commit()

        turns_res = await db.execute(
            select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
        )
        turns = list(turns_res.scalars().all())
        doc_rows = (
            await db.execute(select(SessionDocument.parser_provider).where(SessionDocument.session_id == session_id))
        ).scalars().all()
        ledger_rows = (
            await db.execute(
                select(
                    CreditUsageLedger.provider,
                    CreditUsageLedger.unit_type,
                    CreditUsageLedger.units_used,
                ).where(CreditUsageLedger.session_id == session_id)
            )
        ).all()
        world_state_snapshot = world_state.model_copy(deep=True)

    # Phase B: Generate coaching debrief OUTSIDE session lock so slow LLM calls never block other ops
    debrief_providers: list[str] = []
    report = await generate_coaching_debrief(
        world_state_snapshot,
        turns,
        provider_out=debrief_providers,
        documents_shared_count=len(doc_rows),
        session_doc_providers=list(doc_rows),
        ledger_unit_providers=[(r[0], r[1], int(r[2] or 0)) for r in ledger_rows],
    )

    # Phase C: Persist idempotently under session lock (re-check if another concurrent request finished first)
    async with _get_session_lock(session_id):
        db.expire_all()
        await db.refresh(current_user)
        existing_res = await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
        existing = existing_res.scalar_one_or_none()
        if existing:
            return existing.report_json
        if debrief_providers and debrief_providers[0] != "local_rule_fallback":
            await log_credit_usage(db, debrief_providers[0], "debrief_turns", 1, session_id, user_id=current_user.id)
        debrief = CoachingDebrief(session_id=session_id, report_json=report)
        db.add(debrief)
        await db.commit()
    _session_locks.pop(_lock_key(session_id), None)
    return report


@router.get("/{session_id}/debrief")
async def get_session_debrief(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sim_session = await _get_owned_session(db, session_id, current_user)

    existing_res = await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
    existing = existing_res.scalar_one_or_none()
    if existing:
        return existing.report_json

    # CRITICAL: Never expose hidden reality / coaching debrief while session is still active!
    if sim_session.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Session is still active. End the call first to unlock the coaching debrief.",
        )

    return await end_session_and_build_debrief(session_id, current_user, db)


@router.post("/{session_id}/debrief/translate")
async def translate_session_debrief(
    session_id: str,
    body: TranslateDebriefRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Translate the completed coaching debrief into any Sarvam-supported Indian language via Mayura v1."""
    translate_limiter.hit_or_raise(f"tr:{current_user.id}")
    sim_session = await _get_owned_session(db, session_id, current_user)
    if sim_session.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Debrief cannot be translated while the call is still active.",
        )
    res = await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
    debrief = res.scalar_one_or_none()
    if not debrief:
        raise HTTPException(status_code=404, detail="Debrief not found. Generate the debrief first.")

    report = debrief.report_json or {}
    target_lang = body.target_language_code.strip()

    # Return cached translation immediately (0 API calls & 0 quota consumed)
    existing_translations = report.get("translations") if isinstance(report.get("translations"), dict) else {}
    cached = existing_translations.get(target_lang)
    if isinstance(cached, dict) and cached.get("target_language_code") == target_lang:
        return cached

    await enforce_translate_quota(db, current_user)
    # Log 1 translate_requests row per debrief translation click (NOT 16x from each field call!)
    await log_credit_usage(db, "sarvam", "translate_requests", 1, session_id, user_id=current_user.id)
    await db.commit()

    tr_sem = asyncio.Semaphore(5)

    async def _tr(text: str) -> str:
        if not text or not text.strip():
            return ""
        async with tr_sem:
            # Commit each Mayura call independently so partial failures never roll back billed credits
            async with AsyncSessionLocal() as tr_db:
                translated = await translate_for_learner(
                    db=tr_db,
                    text=text,
                    target_language_code=target_lang,
                    source_language_code="en-IN",
                    session_id=session_id,
                    user_id=current_user.id,
                )
                await tr_db.commit()
                return translated

    try:
        raw_well = [item for item in (report.get("what_went_well") or [])[:4] if isinstance(item, dict)]
        raw_mistakes = [
            item
            for item in (report.get("mistakes_and_missed_opportunities") or report.get("key_mistakes") or [])[:4]
            if isinstance(item, dict)
        ]
        raw_better = [
            item
            for item in (report.get("what_to_say_instead") or report.get("better_responses") or [])[:4]
            if isinstance(item, dict)
        ]

        well_texts = await asyncio.gather(*[_tr(str(item.get("insight") or "")) for item in raw_well])
        mistake_texts = await asyncio.gather(
            *[_tr(str(item.get("what_went_wrong") or item.get("insight") or "")) for item in raw_mistakes]
        )
        better_pairs = await asyncio.gather(
            *[
                asyncio.gather(
                    _tr(str(item.get("better_response") or item.get("suggested_say") or "")),
                    _tr(str(item.get("why_it_works") or item.get("why_better") or "")),
                )
                for item in raw_better
            ]
        )

        well_out = [{**item, "insight": txt} for item, txt in zip(raw_well, well_texts)]
        mistakes_out = [{**item, "what_went_wrong": txt} for item, txt in zip(raw_mistakes, mistake_texts)]
        better_out = [
            {**item, "better_response": pair[0], "why_it_works": pair[1]}
            for item, pair in zip(raw_better, better_pairs)
        ]
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Debrief translation failed for session %s: %s", session_id, exc)
        raise HTTPException(status_code=502, detail="Sarvam Mayura translation failed. Please retry.") from exc

    result_payload = {
        "session_id": session_id,
        "target_language_code": target_lang,
        "what_went_well": well_out,
        "mistakes_and_missed_opportunities": mistakes_out,
        "what_to_say_instead": better_out,
    }
    debrief.report_json = {
        **report,
        "translations": {**existing_translations, target_lang: result_payload},
    }
    await db.commit()
    return result_payload


@router.post("/{session_id}/followup")
async def start_followup_session(
    session_id: str,
    body: StartFollowUpRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Cross-Call Follow-Up Memory: reuses the exact same Customer, pinned voice, and prior-call memory."""
    session_create_limiter.hit_or_raise(f"sess:{current_user.id}")
    await _get_owned_session(db, session_id, current_user)
    await enforce_session_quota(db, current_user)
    effective_voice = _effective_voice_strategy(body.voice_strategy, current_user)
    allow_eleven = is_admin_user(current_user) or settings.limited_allow_elevenlabs
    user_tts_limit = None if is_admin_user(current_user) else current_user.daily_tts_char_limit
    await _await_pending_rubric_tasks(session_id)

    async with _get_session_lock(session_id):
        db.expire_all()
        await db.refresh(current_user)
        parent_session = await _get_owned_session(db, session_id, current_user)
        if parent_session.status != "completed":
            raise HTTPException(
                status_code=409,
                detail="Complete the current call before starting a follow-up call.",
            )

        customer = await db.get(Customer, parent_session.customer_id)
        product = await db.get(Product, parent_session.product_id)
        if not customer or not product:
            raise HTTPException(status_code=404, detail="Session entities missing")

        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        existing_mem = list(customer.relationship_memory_json or [])
        prior_call_num = len(existing_mem) + 1

        # Build compact non-secret summary of the completed call for both Speaking LLM and Lead Info rail
        summary_bits = [
            f"Call #{prior_call_num} ({body.days_elapsed} days ago): ended as {parent_session.final_outcome.replace('_', ' ')}"
        ]
        if world_state.price.lowest_rep_offered_price is not None:
            summary_bits.append(f"lowest price discussed ₹{int(round(world_state.price.lowest_rep_offered_price)):,}")
        if world_state.truth.unresolved_misconceptions:
            summary_bits.append(f"still unresolved: {world_state.truth.unresolved_misconceptions[0]}")
        else:
            summary_bits.append("main product doubts were addressed")

        new_entry = {
            "call_number": prior_call_num,
            "session_id": parent_session.id,
            "days_since_call": body.days_elapsed,
            "outcome": parent_session.final_outcome,
            "lowest_price_offered": world_state.price.lowest_rep_offered_price,
            "unresolved_objections": list(world_state.truth.unresolved_misconceptions),
            "claims_made": list(world_state.truth.claims_made_to_rep[-4:]),
            "summary_text": "; ".join(summary_bits) + ".",
        }
        updated_memory = [*existing_mem, new_entry]
        customer.relationship_memory_json = updated_memory
        customer.pipeline_stage = "followup"

        # Reset call-level patience & outcome for the fresh call while preserving trust, value, claims, self_memory & pinned voice!
        world_state.psych.patience_score = max(55, min(80, world_state.psych.patience_score + 25))
        world_state.psych.should_hangup_gate = False
        world_state.psych.deal_outcome = "in_progress"
        world_state.psych.interruption_count = 0
        world_state.psych.current_emotion = derive_emotion_from_psych(
            world_state.psych.trust_score,
            world_state.psych.patience_score,
            world_state.psych.perceived_value_score,
            world_state.psych.initial_mood,
        )
        customer.world_state_json = world_state.model_dump()

        followup_session = SimulationSession(
            user_id=parent_session.user_id,
            product_id=product.id,
            customer_id=customer.id,
            channel_type=parent_session.channel_type,
            lead_info_level=parent_session.lead_info_level,
            practice_skill_focus=parent_session.practice_skill_focus,
            parent_session_id=parent_session.id,
            branch_from_turn_index=None,
            is_practice_branch=False,
            prompt_version=PROMPT_SUITE_VERSION,
            recording_consent_granted=parent_session.recording_consent_granted,
            status="active",
            final_outcome="in_progress",
        )
        db.add(followup_session)
        await db.flush()

        first_name = world_state.identity.full_name.split()[0]
        days = body.days_elapsed
        if world_state.psych.language_style == "hinglish":
            if world_state.pinned_voice.gender == "male":
                opening_line = (
                    f"Haan, {first_name} bol raha hoon—{days} din pehle hamari baat hui thi na? Bataiye, kya update hai?"
                )
            else:
                opening_line = (
                    f"Haan, {first_name} bol rahi hoon—{days} din pehle hamari baat hui thi na? Bataiye, kya update hai?"
                )
        else:
            opening_line = (
                f"Hello, {first_name} here—we spoke about {days} days ago, right? What's the update?"
            )

        tts_res = await synthesize_pinned_customer_voice(
            db=db,
            text=opening_line,
            pinned_voice=world_state.pinned_voice,
            emotion=world_state.psych.current_emotion,
            session_id=followup_session.id,
            silent_dev_override=(effective_voice == "silent_dev"),
            user_id=current_user.id,
            user_tts_char_limit=user_tts_limit,
            allow_elevenlabs=allow_eleven,
            tts_mode=body.tts_mode,
        )

        turn0 = SessionTurn(
            session_id=followup_session.id,
            turn_index=0,
            speaker="customer",
            transcript=opening_line,
            state_snapshot_json=world_state.model_dump(),
            tts_latency_ms=tts_res.latency_ms,
        )
        db.add(turn0)
        await db.commit()

        sanitized_mem = _sanitize_relationship_memory_for_client(updated_memory)
        return {
            "session_id": followup_session.id,
            "status": followup_session.status,
            "parent_session_id": parent_session.id,
            "is_practice_branch": False,
            "call_number": len(updated_memory) + 1,
            "days_elapsed": body.days_elapsed,
            "relationship_memory": sanitized_mem,
            "self_memory_active": bool(world_state.self_memory.buying_for or world_state.self_memory.current_situation),
            "product": {
                "id": product.id,
                "name": product.name,
                "selling_price": product.selling_price,
                "short_description": product.short_description,
                "verified_facts": product.verified_facts_json,
            },
            "lead_card": filter_lead_card_for_trainee(world_state, parent_session.lead_info_level),
            "pinned_voice": world_state.pinned_voice.model_dump(),
            "opening_turn": {
                "turn_index": 0,
                "speaker": "customer",
                "transcript": opening_line,
                "audio_base64": tts_res.audio_base64,
                "audio_mime_type": tts_res.mime_type,
                "use_browser_speech_fallback": tts_res.use_browser_speech_fallback,
                "tts_latency_ms": tts_res.latency_ms,
            },
        }


@router.post("/{session_id}/branch")
async def create_isolated_retry_branch(
    session_id: str,
    body: StartBranchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Isolated Retry Branching: forks a practice session from an exact historical turn without mutating parent."""
    session_create_limiter.hit_or_raise(f"sess:{current_user.id}")
    await _get_owned_session(db, session_id, current_user)
    await enforce_session_quota(db, current_user)
    await _await_pending_rubric_tasks(session_id)

    parent_session = await _get_owned_session(db, session_id, current_user)
    parent_customer = await db.get(Customer, parent_session.customer_id)
    product = await db.get(Product, parent_session.product_id)
    if not parent_customer or not product:
        raise HTTPException(status_code=404, detail="Session entities missing")

    turns_res = await db.execute(
        select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
    )
    parent_turns = list(turns_res.scalars().all())
    turns_up_to = [t for t in parent_turns if t.turn_index <= body.branch_from_turn_index]
    if not turns_up_to or turns_up_to[-1].turn_index != body.branch_from_turn_index:
        raise HTTPException(
            status_code=400,
            detail=f"Turn index {body.branch_from_turn_index} not found in parent session.",
        )

    anchor_turn = turns_up_to[-1]
    restored_state = CustomerWorldState.model_validate(anchor_turn.state_snapshot_json)

    # Ensure branched call is playable even if forked from a terminal turn
    if restored_state.psych.deal_outcome != "in_progress":
        restored_state.psych.deal_outcome = "in_progress"
        restored_state.psych.should_hangup_gate = False
        restored_state.psych.patience_score = max(25, restored_state.psych.patience_score)
        restored_state.psych.current_emotion = derive_emotion_from_psych(
            restored_state.psych.trust_score,
            restored_state.psych.patience_score,
            restored_state.psych.perceived_value_score,
            restored_state.psych.initial_mood,
        )

    if body.voice_strategy == "silent_dev":
        restored_state.pinned_voice.provider = "browser_fallback"

    # Create an ISOLATED Customer copy so parent Customer's world_state_json & relationship_memory_json are NEVER mutated!
    branch_customer = Customer(
        user_id=parent_customer.user_id,
        product_id=parent_customer.product_id,
        full_name=parent_customer.full_name,
        difficulty=parent_customer.difficulty,
        generation_mode=parent_customer.generation_mode,
        pinned_voice_provider=restored_state.pinned_voice.provider,
        pinned_voice_id=restored_state.pinned_voice.voice_id,
        world_state_json=restored_state.model_dump(),
        relationship_memory_json=list(parent_customer.relationship_memory_json or []),
        pipeline_stage="practice_branch",
    )
    db.add(branch_customer)
    await db.flush()

    branch_session = SimulationSession(
        user_id=parent_session.user_id,
        product_id=product.id,
        customer_id=branch_customer.id,
        channel_type=parent_session.channel_type,
        lead_info_level=parent_session.lead_info_level,
        practice_skill_focus=parent_session.practice_skill_focus,
        parent_session_id=parent_session.id,
        branch_from_turn_index=body.branch_from_turn_index,
        is_practice_branch=True,
        prompt_version=PROMPT_SUITE_VERSION,
        recording_consent_granted=parent_session.recording_consent_granted,
        status="active",
        final_outcome="in_progress",
    )
    db.add(branch_session)
    await db.flush()

    copied_turns = [
        SessionTurn(
            session_id=branch_session.id,
            turn_index=t.turn_index,
            speaker=t.speaker,
            transcript=t.transcript,
            detected_price_offer=t.detected_price_offer,
            rubric_tags_json=list(t.rubric_tags_json or []),
            state_snapshot_json=dict(t.state_snapshot_json or {}),
            audio_offset_ms=t.audio_offset_ms,
            stt_latency_ms=t.stt_latency_ms,
            llm_latency_ms=t.llm_latency_ms,
            tts_latency_ms=t.tts_latency_ms,
        )
        for t in turns_up_to
    ]
    db.add_all(copied_turns)
    await db.commit()

    return {
        "session_id": branch_session.id,
        "status": branch_session.status,
        "is_practice_branch": True,
        "parent_session_id": parent_session.id,
        "branch_from_turn_index": body.branch_from_turn_index,
        "self_memory_active": bool(restored_state.self_memory.buying_for or restored_state.self_memory.current_situation),
        "product": {
            "id": product.id,
            "name": product.name,
            "selling_price": product.selling_price,
            "short_description": product.short_description,
            "verified_facts": product.verified_facts_json,
        },
        "lead_card": filter_lead_card_for_trainee(restored_state, parent_session.lead_info_level),
        "pinned_voice": restored_state.pinned_voice.model_dump(),
        "live_mood_indicator": restored_state.psych.current_emotion.replace("_", " "),
        "turns": [
            {
                "turn_index": t.turn_index,
                "speaker": t.speaker,
                "transcript": t.transcript,
                "stt_latency_ms": t.stt_latency_ms,
                "llm_latency_ms": t.llm_latency_ms,
                "tts_latency_ms": t.tts_latency_ms,
            }
            for t in copied_turns
        ],
    }


@router.get("/{session_id}/documents")
async def list_session_documents(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """List documents shared with the AI customer during this session."""
    await _get_owned_session(db, session_id, current_user)
    res = await db.execute(
        select(SessionDocument)
        .where(SessionDocument.session_id == session_id)
        .order_by(SessionDocument.created_at.desc())
    )
    rows = res.scalars().all()
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "provider": d.parser_provider,
            "chunk_count": len(d.chunks_json or []),
            "preview": (d.full_text or "")[:240],
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in rows
    ]


@router.post("/{session_id}/documents")
async def upload_session_document(
    session_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Share a brochure, pricing sheet, or SLA mid-call (parsed via Sarvam Document AI + indexed for RAG)."""
    onboarding_limiter.hit_or_raise(f"sdoc:{current_user.id}")
    sim_session = await _get_owned_session(db, session_id, current_user)
    if sim_session.status == "completed":
        raise HTTPException(status_code=400, detail="Cannot share documents on a completed session")

    raw_bytes = await _read_upload_bounded(file, max_bytes=MAX_SESSION_DOC_BYTES)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded document is empty")

    filename = (file.filename or "document.pdf")[:255]
    content_type = file.content_type or "application/pdf"
    extracted_text, doc_provider = await parse_document_with_sarvam(raw_bytes, filename, content_type)
    chunks = chunk_document_text(extracted_text)
    if not chunks:
        raise HTTPException(status_code=400, detail="No readable text could be extracted from that document.")

    if doc_provider == "sarvam_doc_ai":
        await log_credit_usage(db, "sarvam", "doc_ai_pages", 1, session_id, user_id=current_user.id)

    doc_row = SessionDocument(
        session_id=session_id,
        user_id=current_user.id,
        filename=filename,
        parser_provider=doc_provider,
        full_text=extracted_text[:20000],
        chunks_json=chunks,
    )
    db.add(doc_row)
    await db.commit()
    await db.refresh(doc_row)

    return {
        "id": doc_row.id,
        "filename": doc_row.filename,
        "provider": doc_row.parser_provider,
        "chunk_count": len(chunks),
        "preview": extracted_text[:240],
        "created_at": doc_row.created_at.isoformat() if doc_row.created_at else None,
    }


@router.post("/{session_id}/debrief/dictate")
async def dictate_debrief_note(
    session_id: str,
    audio_file: UploadFile = File(...),
    language_code: str = Form(default="auto"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Dictate a clean, filler-free post-call CRM note using Sarvam Dictate (POST /v2/dictate)."""
    sim_session = await _get_owned_session(db, session_id, current_user)
    if sim_session.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="End the call first before dictating post-call debrief notes.",
        )
    if not is_admin_user(current_user):
        await enforce_sarvam_credit_lock(db, current_user)

    raw_bytes = await _read_upload_bounded(audio_file)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload")

    debrief_row = (
        await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
    ).scalar_one_or_none()
    if not debrief_row:
        raise HTTPException(status_code=404, detail="Debrief report not found for this session")

    product = await db.get(Product, sim_session.product_id)
    customer = await db.get(Customer, sim_session.customer_id)
    vocab = [v for v in [product.name if product else "", customer.full_name if customer else ""] if v]
    context = f"Post-call sales debrief note for {product.name if product else 'product'} call."

    res = await dictate_post_call_note(
        audio_bytes=raw_bytes,
        filename=audio_file.filename or "note.webm",
        language_code=language_code,
        vocabulary=vocab,
        context=context,
    )
    if res["provider"] == "sarvam_dictate":
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="dictate_requests",
            units_used=1,
            session_id=session_id,
            user_id=current_user.id,
        )

    new_note = {
        "id": f"note-{int(time.time() * 1000)}",
        "formatted_text": res["formatted_text"],
        "raw_transcript": res["raw_transcript"],
        "corrections": res["corrections"],
        "language_code": res["language_code"],
        "model": res["model"],
        "provider": res["provider"],
        "latency_ms": res["latency_ms"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    report_copy = dict(debrief_row.report_json or {})
    notes = list(report_copy.get("dictated_notes") or [])
    notes.append(new_note)
    report_copy["dictated_notes"] = notes

    if res["provider"] == "sarvam_dictate":
        stack = [dict(b) for b in (report_copy.get("sarvam_stack_used") or [])]
        found = False
        for badge in stack:
            if badge.get("key") == "dictate":
                badge["active"] = True
                found = True
        if not found:
            stack.append({"product": "Sarvam Dictate (v2/dictate)", "key": "dictate", "active": True})
        report_copy["sarvam_stack_used"] = stack

    debrief_row.report_json = report_copy
    await db.commit()
    return {"note": new_note, "dictated_notes": notes}


@router.delete("/{session_id}")
async def purge_session_data_dpdp(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """DPDP 1-click deletion of a simulation session's transcript, snapshots, customer record, and coaching report."""
    # Validate existence & ownership BEFORE allocating an entry in _session_locks (prevents memory DoS)
    await _get_owned_session(db, session_id, current_user)
    lock = _get_session_lock(session_id)
    async with lock:
        sim_session = await _get_owned_session(db, session_id, current_user)

        customer_id = sim_session.customer_id
        await db.execute(delete(SessionDocument).where(SessionDocument.session_id == session_id))
        await db.execute(delete(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
        await db.execute(delete(SessionTurn).where(SessionTurn.session_id == session_id))
        await db.delete(sim_session)
        await db.flush()

        # Also clean up orphaned Customer row if no other sessions reference it
        remaining_count = (
            await db.execute(
                select(func.count(SimulationSession.id)).where(SimulationSession.customer_id == customer_id)
            )
        ).scalar_one()
        if remaining_count == 0:
            await db.execute(delete(ProactiveEvent).where(ProactiveEvent.customer_id == customer_id))
            await db.execute(delete(Customer).where(Customer.id == customer_id))

        await db.commit()

    speculator.clear_session(session_id)
    _cancel_and_cleanup_session_runtime(session_id)
    return {"deleted": True, "session_id": session_id}
