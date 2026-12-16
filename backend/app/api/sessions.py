"""Simulation Sessions API: Start Call, Voice/Text Turn Loop, Background Rubric & Debrief."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.system import get_or_create_solo_learner
from app.database import AsyncSessionLocal, get_db
from app.engines.coaching_engine import generate_coaching_debrief
from app.engines.conversation_engine import (
    evaluate_rubric_delta,
    run_fast_speaking_turn,
    run_slow_rubric_update,
)
from app.engines.generator_engine import filter_lead_card_for_trainee, generate_customer_world_state
from app.engines.offer_parser import SyncTurnSignals
from app.engines.pricing_decision import derive_emotion_from_psych, evaluate_pricing_and_gates
from app.engines.rubric_scorer import apply_bounded_rubric_update
from app.models.domain import CustomerWorldState
from app.models.entities import CoachingDebrief, Customer, Product, SessionTurn, SimulationSession
from app.prompts.registry import PROMPT_SUITE_VERSION
from app.voice.router import log_credit_usage, synthesize_pinned_customer_voice, transcribe_trainee_audio

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
logger = logging.getLogger(__name__)

MAX_AUDIO_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety limit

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


class StartSessionRequest(BaseModel):
    product_id: str
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    language_style: Literal["hinglish", "english"] = "hinglish"
    lead_info_level: Literal["minimal", "basic", "detailed"] = "basic"
    voice_strategy: Literal["auto", "sarvam", "elevenlabs", "silent_dev"] | None = None
    archetype_override: str | None = None


class StartFollowUpRequest(BaseModel):
    days_elapsed: int = Field(default=3, ge=1, le=90)
    voice_strategy: Literal["auto", "sarvam", "elevenlabs", "silent_dev"] | None = None


class StartBranchRequest(BaseModel):
    branch_from_turn_index: int = Field(ge=0)
    voice_strategy: Literal["auto", "sarvam", "elevenlabs", "silent_dev"] | None = None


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


async def _background_rubric_job(
    session_id: str,
    customer_id: str,
    rep_turn_id: str,
    cust_turn_id: str,
    judge_state_snapshot: CustomerWorldState,
    rep_transcript: str,
    customer_reply: str,
    sync_interrupted: bool,
) -> None:
    """Async Slow-Path updater: runs LLM judge OUTSIDE lock (0ms voice latency), merges delta INSIDE lock."""
    try:
        # 1. Slow LLM evaluation outside session lock so concurrent voice turns don't wait on rubric API latency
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

                fresh_state = CustomerWorldState.model_validate(cust.world_state_json)
                fresh_state = apply_bounded_rubric_update(
                    state=fresh_state,
                    observed_tags=delta.tags,
                    resolved_misconceptions=delta.resolved_misconceptions,
                    new_customer_claim=delta.new_customer_claim,
                    approval_satisfied=delta.approval_satisfied,
                    sync_interrupted=sync_interrupted,
                    new_self_fact=delta.new_self_fact,
                )
                fresh_state = evaluate_pricing_and_gates(fresh_state, SyncTurnSignals())

                cust.world_state_json = fresh_state.model_dump()
                rep_turn.rubric_tags_json = delta.tags
                if cust_turn is not None:
                    cust_turn.state_snapshot_json = fresh_state.model_dump()

                await log_credit_usage(bg_db, "llm_rubric", "turns", 1, session_id)
                await bg_db.commit()
    except asyncio.CancelledError:
        return
    except Exception:
        logger.exception("Background rubric job failed for session %s", session_id)


@router.post("")
async def start_simulation_session(
    body: StartSessionRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await get_or_create_solo_learner(db)
    product = await db.get(Product, body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product playbook not found")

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
        voice_strategy_override=body.voice_strategy,
        product_category=product.category or "",
        product_description=product.short_description or "",
        target_buyer_summary=product.target_buyer_summary or "",
    )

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
    opening_line = (
        f"Hello? Haan, {first_name} bol raha hoon—kis silsile mein call kiya?"
        if world_state.psych.language_style == "hinglish" and world_state.pinned_voice.gender == "male"
        else f"Hello? Haan, {first_name} bol rahi hoon—kahan se call kar rahe hain?"
        if world_state.psych.language_style == "hinglish"
        else f"Hello, {first_name} speaking. Who's calling?"
    )

    tts_res = await synthesize_pinned_customer_voice(
        db=db,
        text=opening_line,
        pinned_voice=world_state.pinned_voice,
        emotion=world_state.psych.current_emotion,
        session_id=sim_session.id,
        silent_dev_override=(body.voice_strategy == "silent_dev"),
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

    return {
        "session_id": sim_session.id,
        "status": sim_session.status,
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


@router.get("/{session_id}")
async def get_session_state_for_client(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    sim_session = await db.get(SimulationSession, session_id)
    if not sim_session:
        raise HTTPException(status_code=404, detail="Session not found")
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
            {
                "turn_index": t.turn_index,
                "speaker": t.speaker,
                "transcript": t.transcript,
                "stt_latency_ms": t.stt_latency_ms,
                "llm_latency_ms": t.llm_latency_ms,
                "tts_latency_ms": t.tts_latency_ms,
            }
            for t in turns
        ],
    }


@router.post("/{session_id}/turn")
async def process_conversation_turn(
    session_id: str,
    transcript: str | None = Form(default=None),
    interrupted_customer: bool = Form(default=False),
    silent_dev: bool = Form(default=False),
    sync_rubric_for_test: bool = Form(default=False),
    audio_file: UploadFile | None = File(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    raw_audio_bytes: bytes | None = None
    audio_filename = "turn.webm"
    if not (transcript or "").strip() and audio_file is not None:
        raw_audio_bytes = await audio_file.read()
        audio_filename = audio_file.filename or "turn.webm"
        if not raw_audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio upload")
        if len(raw_audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Audio upload exceeds 15 MB limit")

    async with _get_session_lock(session_id):
        db.expire_all()
        sim_session = await db.get(SimulationSession, session_id)
        if not sim_session:
            raise HTTPException(status_code=404, detail="Session not found")
        if sim_session.status == "completed":
            raise HTTPException(status_code=400, detail="Session has already ended")

        customer = await db.get(Customer, sim_session.customer_id)
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found")

        world_state = CustomerWorldState.model_validate(customer.world_state_json)

        # 1. Obtain trainee transcript (either direct text/browser-STT or server audio upload)
        stt_ms = 0
        rep_text = (transcript or "").strip()
        if not rep_text and raw_audio_bytes is not None:
            try:
                stt_res = await transcribe_trainee_audio(
                    db=db,
                    audio_bytes=raw_audio_bytes,
                    filename=audio_filename,
                    language_hint=world_state.psych.language_style,
                    session_id=session_id,
                )
            except RuntimeError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            rep_text = stt_res.transcript
            stt_ms = stt_res.latency_ms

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

        # 3. Synchronous Pre-Speech Gate + Sanitized Character Speaking LLM
        fast_res = await run_fast_speaking_turn(
            state=world_state,
            conversation_history=history,
            rep_transcript=rep_text,
            interrupted_customer=interrupted_customer,
            relationship_memory=customer.relationship_memory_json or [],
        )
        world_state = fast_res.updated_state
        await log_credit_usage(db, fast_res.llm_provider, "turns", 1, session_id)

        # 4. Synthesize Pinned Customer Voice
        tts_res = await synthesize_pinned_customer_voice(
            db=db,
            text=fast_res.customer_reply,
            pinned_voice=world_state.pinned_voice,
            emotion=world_state.psych.current_emotion,
            session_id=session_id,
            silent_dev_override=silent_dev,
        )

        rep_turn = SessionTurn(
            session_id=session_id,
            turn_index=next_idx,
            speaker="trainee",
            transcript=rep_text,
            detected_price_offer=fast_res.sync_signals.offered_price,
            state_snapshot_json=world_state.model_dump(),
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
            world_state, tags = await run_slow_rubric_update(
                world_state,
                rep_text,
                fast_res.customer_reply,
                sync_interrupted=interrupted_customer,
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
            "call_ended": call_ended,
            "outcome": world_state.psych.deal_outcome,
        }


@router.post("/{session_id}/end")
async def end_session_and_build_debrief(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    # Await any in-flight background rubric tasks cleanly before building debrief (no 50ms guesswork!)
    await _await_pending_rubric_tasks(session_id)

    async with _get_session_lock(session_id):
        db.expire_all()
        sim_session = await db.get(SimulationSession, session_id)
        if not sim_session:
            raise HTTPException(status_code=404, detail="Session not found")

        existing_res = await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
        existing = existing_res.scalar_one_or_none()
        if existing:
            return existing.report_json

        customer = await db.get(Customer, sim_session.customer_id)
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found")

        # Refresh customer to guarantee we read the latest committed state from any background rubric task
        await db.refresh(customer)
        world_state = CustomerWorldState.model_validate(customer.world_state_json)
        if sim_session.status != "completed":
            sim_session.status = "completed"
            if world_state.psych.deal_outcome == "in_progress":
                world_state.psych.deal_outcome = "deferred_followup"
                customer.world_state_json = world_state.model_dump()
            sim_session.final_outcome = world_state.psych.deal_outcome
            sim_session.ended_at = datetime.now(timezone.utc)

        turns_res = await db.execute(
            select(SessionTurn).where(SessionTurn.session_id == session_id).order_by(SessionTurn.turn_index.asc())
        )
        turns = list(turns_res.scalars().all())

        report = await generate_coaching_debrief(world_state, turns)
        debrief = CoachingDebrief(session_id=session_id, report_json=report)
        db.add(debrief)
        await db.commit()
        return report


@router.get("/{session_id}/debrief")
async def get_session_debrief(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    sim_session = await db.get(SimulationSession, session_id)
    if not sim_session:
        raise HTTPException(status_code=404, detail="Session not found")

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

    return await end_session_and_build_debrief(session_id, db)


@router.post("/{session_id}/followup")
async def start_followup_session(
    session_id: str,
    body: StartFollowUpRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Cross-Call Follow-Up Memory: reuses the exact same Customer, pinned voice, and prior-call memory."""
    await _await_pending_rubric_tasks(session_id)

    async with _get_session_lock(session_id):
        db.expire_all()
        parent_session = await db.get(SimulationSession, session_id)
        if not parent_session:
            raise HTTPException(status_code=404, detail="Parent session not found")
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
            silent_dev_override=(body.voice_strategy == "silent_dev"),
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
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Isolated Retry Branching: forks a practice session from an exact historical turn without mutating parent."""
    await _await_pending_rubric_tasks(session_id)

    parent_session = await db.get(SimulationSession, session_id)
    if not parent_session:
        raise HTTPException(status_code=404, detail="Parent session not found")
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


@router.delete("/{session_id}")
async def purge_session_data_dpdp(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """DPDP 1-click deletion of a simulation session's transcript, snapshots, customer record, and coaching report."""
    lock = _get_session_lock(session_id)
    async with lock:
        sim_session = await db.get(SimulationSession, session_id)
        if not sim_session:
            raise HTTPException(status_code=404, detail="Session not found")

        customer_id = sim_session.customer_id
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
            await db.execute(delete(Customer).where(Customer.id == customer_id))

        await db.commit()

    _cancel_and_cleanup_session_runtime(session_id)
    return {"deleted": True, "session_id": session_id}
