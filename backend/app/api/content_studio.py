"""Sarvam Content Studio Voice Cloning API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.engines.content_studio import (
    create_cloned_voice,
    delete_cloned_voice,
    list_cloned_voices,
    synthesize_cloned_voice,
)
from app.models.entities import User
from app.voice.router import log_credit_usage

router = APIRouter(prefix="/api/content-studio", tags=["content-studio"])

_MAX_AUDIO_BYTES = 10 * 1024 * 1024
_READ_CHUNK_BYTES = 256 * 1024


class PreviewVoiceRequest(BaseModel):
    voice_id: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=1000)
    language_code: str = Field(default="hi-IN", max_length=24)
    silent_dev: bool = Field(default=False)


async def _read_bounded_upload(upload: UploadFile, max_bytes: int = _MAX_AUDIO_BYTES) -> bytes:
    total = 0
    chunks: list[bytes] = []
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Audio file exceeds 10 MB limit")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/voices")
async def get_cloned_voices(
    current_user: User = Depends(get_current_user),
) -> dict:
    """List cloned voices available in Sarvam Content Studio."""
    _ = current_user
    voices = await list_cloned_voices()
    return {
        "voices": voices,
        "provider": "sarvam_content_studio",
    }


@router.post("/voices")
async def upload_cloned_voice(
    audio_file: UploadFile = File(...),
    name: str = Form(...),
    description: str = Form(default=""),
    language: str = Form(default="en-IN", max_length=12),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Upload a voice sample (max 10 MB) to create a cloned voice in Sarvam Content Studio."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Voice name is required")

    audio_bytes = await _read_bounded_upload(audio_file, _MAX_AUDIO_BYTES)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty")

    result = await create_cloned_voice(
        audio_bytes=audio_bytes,
        filename=audio_file.filename or "voice_sample.wav",
        name=clean_name,
        description=(description or "").strip(),
        language=language.strip(),
    )
    if result.get("ok"):
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="content_studio_ops",
            units_used=1,
            session_id=None,
            user_id=current_user.id,
        )
        await db.commit()
    return {**result, "provider": "sarvam_content_studio"}


@router.post("/preview")
async def preview_cloned_voice(
    body: PreviewVoiceRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Preview a cloned voice; falls back to browser speech in silent_dev or when no API key is set."""
    api_key = (settings.sarvam_api_key or "").strip()
    if body.silent_dev or not api_key:
        return {
            "audio_base64": None,
            "audio_mime_type": "audio/wav",
            "latency_ms": 0,
            "use_browser_speech_fallback": True,
            "provider": "browser_fallback",
            "voice_id": body.voice_id,
            "language_code": body.language_code,
        }

    audio_b64, mime_type, latency_ms = await synthesize_cloned_voice(
        text=body.text,
        voice_id=body.voice_id,
        language_code=body.language_code,
    )
    if audio_b64:
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="content_studio_ops",
            units_used=1,
            session_id=None,
            user_id=current_user.id,
        )
        await db.commit()
    use_fallback = audio_b64 is None
    return {
        "audio_base64": audio_b64,
        "audio_mime_type": mime_type,
        "latency_ms": latency_ms,
        "use_browser_speech_fallback": use_fallback,
        "provider": "browser_fallback" if use_fallback else "sarvam_content_studio",
        "voice_id": body.voice_id,
        "language_code": body.language_code,
    }


@router.delete("/voices/{voice_id}")
async def remove_cloned_voice(
    voice_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Delete a cloned voice from Sarvam Content Studio."""
    result = await delete_cloned_voice(voice_id)
    if result.get("ok"):
        await log_credit_usage(
            db=db,
            provider="sarvam",
            unit_type="content_studio_ops",
            units_used=1,
            session_id=None,
            user_id=current_user.id,
        )
        await db.commit()
    return {**result, "provider": "sarvam_content_studio"}
