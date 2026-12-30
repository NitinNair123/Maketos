"""Session Debrief, Translation, Dictation, and Shared Documents routes."""

import asyncio
import logging
import sys
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.sessions_runtime import (
    MAX_SESSION_DOC_BYTES,
    _get_owned_session,
    _read_upload_bounded,
)
from app.auth import (
    enforce_sarvam_credit_lock,
    enforce_translate_quota,
    get_current_user,
    is_admin_user,
)
from app.database import AsyncSessionLocal, get_db
from app.engines.document_ai import parse_document_with_sarvam
from app.engines.rag_engine import chunk_document_text
from app.models.entities import CoachingDebrief, Customer, Product, SessionDocument, User
from app.providers_modes import describe_provider_mode
from app.security import onboarding_limiter, translate_limiter
from app.voice.router import log_credit_usage

debrief_router = APIRouter()
logger = logging.getLogger(__name__)


class TranslateDebriefRequest(BaseModel):
    target_language_code: str = Field(min_length=2, max_length=12)


@debrief_router.get("/{session_id}/debrief")
async def get_session_debrief(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sim_session = await _get_owned_session(db, session_id, current_user)

    async def _attach_provider_mode(report: dict) -> dict:
        cust = await db.get(Customer, sim_session.customer_id)
        mode = "legacy"
        if cust and isinstance(cust.world_state_json, dict):
            mode = str(cust.world_state_json.get("provider_mode") or "legacy")
        return {
            **report,
            "provider_mode": mode,
            "provider_mode_info": describe_provider_mode(mode),
        }

    existing_res = await db.execute(select(CoachingDebrief).where(CoachingDebrief.session_id == session_id))
    existing = existing_res.scalar_one_or_none()
    if existing:
        return await _attach_provider_mode(existing.report_json)

    # CRITICAL: Never expose hidden reality / coaching debrief while session is still active!
    if sim_session.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Session is still active. End the call first to unlock the coaching debrief.",
        )

    sessions_mod = sys.modules.get("app.api.sessions")
    end_fn = getattr(sessions_mod, "end_session_and_build_debrief", None) if sessions_mod is not None else None
    if end_fn is None:
        raise HTTPException(status_code=500, detail="Session debrief handler unavailable.")
    built = await end_fn(session_id, current_user, db)
    return await _attach_provider_mode(built) if isinstance(built, dict) else built


@debrief_router.post("/{session_id}/debrief/translate")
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
                sessions_mod = sys.modules.get("app.api.sessions")
                tr_fn = getattr(sessions_mod, "translate_for_learner", None) if sessions_mod is not None else None
                if tr_fn is None:
                    from app.voice.router import translate_for_learner as tr_fn

                translated = await tr_fn(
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


@debrief_router.get("/{session_id}/documents")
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


@debrief_router.post("/{session_id}/documents")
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


@debrief_router.post("/{session_id}/debrief/dictate")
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

    sessions_mod = sys.modules.get("app.api.sessions")
    dictate_fn = getattr(sessions_mod, "dictate_post_call_note", None) if sessions_mod is not None else None
    if dictate_fn is None:
        from app.engines.dictate_engine import dictate_post_call_note as dictate_fn

    res = await dictate_fn(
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
