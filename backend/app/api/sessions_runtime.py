"""Bounded in-memory runtime state and shared helpers for simulation sessions."""

import asyncio
import logging
import time
from fastapi import HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import is_admin_user
from app.models.entities import SimulationSession, User

logger = logging.getLogger(__name__)

MAX_AUDIO_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety limit
MAX_SESSION_DOC_BYTES = 10 * 1024 * 1024   # 10 MB safety limit
_UPLOAD_CHUNK_BYTES = 64 * 1024

MAX_IDEMPOTENCY_ENTRIES = 1024
MAX_SESSION_LOCKS = 2048
_IDEMPOTENCY_TTL_S = 60.0

# Per-session asyncio locks & tracked background rubric tasks (keyed by (loop_id, session_id) for test-loop safety)
_session_locks: dict[tuple[int, str], asyncio.Lock] = {}
_pending_rubric_tasks: dict[tuple[int, str], set[asyncio.Task]] = {}
# Bounded TTL cache for Idempotency-Key deduplication on POST /api/sessions
_idempotency_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def _lock_key(session_id: str) -> tuple[int, str]:
    return (id(asyncio.get_running_loop()), session_id)


def _evict_idle_session_locks() -> None:
    """Evict unlocked, idle entries when _session_locks reaches MAX_SESSION_LOCKS."""
    if len(_session_locks) < MAX_SESSION_LOCKS:
        return
    overflow = (len(_session_locks) - MAX_SESSION_LOCKS) + 1
    idle_keys = [
        k
        for k, lock in _session_locks.items()
        if not lock.locked() and k not in _pending_rubric_tasks
    ]
    for k in idle_keys[:overflow]:
        _session_locks.pop(k, None)


def _get_session_lock(session_id: str) -> asyncio.Lock:
    key = _lock_key(session_id)
    lock = _session_locks.get(key)
    if lock is None:
        _evict_idle_session_locks()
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


def _prune_expired_idempotency_entries(now: float) -> None:
    expired = [k for k, (exp, _) in _idempotency_cache.items() if exp <= now]
    for k in expired:
        _idempotency_cache.pop(k, None)


def _get_idempotent_response(user_id: str, key: str | None) -> dict | None:
    if not key:
        return None
    now = time.monotonic()
    _prune_expired_idempotency_entries(now)
    hit = _idempotency_cache.get((user_id, key))
    return hit[1] if hit and hit[0] > now else None


def _store_idempotent_response(user_id: str, key: str | None, payload: dict) -> None:
    if not key:
        return
    now = time.monotonic()
    _prune_expired_idempotency_entries(now)
    while len(_idempotency_cache) >= MAX_IDEMPOTENCY_ENTRIES:
        oldest = min(_idempotency_cache.items(), key=lambda item: item[1][0])[0]
        _idempotency_cache.pop(oldest, None)
    _idempotency_cache[(user_id, key)] = (now + _IDEMPOTENCY_TTL_S, payload)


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


async def _get_owned_session(db: AsyncSession, session_id: str, user: User) -> SimulationSession:
    sim_session = await db.get(SimulationSession, session_id)
    if not sim_session:
        raise HTTPException(status_code=404, detail="Session not found")
    if not is_admin_user(user) and sim_session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    return sim_session
