"""Tests for Base import-cycle fix, bounded runtime state, global exception handler, and route parity."""

import pytest
from httpx import ASGITransport, AsyncClient

import app.database
import app.models.base
import app.models.entities
from app.api import sessions as sessions_api
from app.api import sessions_runtime as runtime
from app.main import app as fastapi_app


def test_shared_declarative_base_identity():
    assert app.models.base.Base is app.database.Base is app.models.entities.Base


def test_sessions_reexports_runtime_symbols():
    assert sessions_api._session_locks is runtime._session_locks
    assert sessions_api._pending_rubric_tasks is runtime._pending_rubric_tasks
    assert sessions_api._idempotency_cache is runtime._idempotency_cache
    assert sessions_api._await_pending_rubric_tasks is runtime._await_pending_rubric_tasks
    assert sessions_api.shutdown_session_runtime is runtime.shutdown_session_runtime


def test_idempotency_cache_is_bounded():
    runtime._idempotency_cache.clear()
    try:
        total = runtime.MAX_IDEMPOTENCY_ENTRIES + 50
        for i in range(total):
            runtime._store_idempotent_response("u1", f"k-{i}", {"idx": i})
        assert len(runtime._idempotency_cache) <= runtime.MAX_IDEMPOTENCY_ENTRIES
        # Oldest entries should have been evicted; newest retained
        assert runtime._get_idempotent_response("u1", "k-0") is None
        assert runtime._get_idempotent_response("u1", f"k-{total - 1}") == {"idx": total - 1}
    finally:
        runtime._idempotency_cache.clear()


@pytest.mark.asyncio
async def test_session_locks_evict_idle_entries_when_over_cap():
    runtime._session_locks.clear()
    runtime._pending_rubric_tasks.clear()
    try:
        # Hold one lock active to verify it is NOT evicted
        held_lock = runtime._get_session_lock("held-session")
        await held_lock.acquire()
        total = runtime.MAX_SESSION_LOCKS + 25
        for i in range(total):
            runtime._get_session_lock(f"idle-{i}")
        assert len(runtime._session_locks) <= runtime.MAX_SESSION_LOCKS
        held_key = runtime._lock_key("held-session")
        assert held_key in runtime._session_locks
        assert runtime._session_locks[held_key] is held_lock
    finally:
        if "held_lock" in locals() and held_lock.locked():
            held_lock.release()
        runtime._session_locks.clear()


@pytest.mark.asyncio
async def test_global_exception_handler_returns_structured_500_without_traceback():
    route_path = "/__test_unhandled_boom"

    async def _boom():
        raise RuntimeError("sensitive internal secret traceback marker")

    fastapi_app.add_api_route(route_path, _boom, methods=["GET"])
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(route_path, headers={"X-Request-ID": "req-err-42"})
        assert resp.status_code == 500
        body = resp.json()
        assert body == {"detail": "Internal server error", "request_id": "req-err-42"}
        assert "Traceback" not in resp.text
        assert "sensitive internal secret" not in resp.text
    finally:
        fastapi_app.router.routes[:] = [r for r in fastapi_app.router.routes if getattr(r, "path", None) != route_path]


def test_debrief_and_document_route_parity():
    paths = fastapi_app.openapi()["paths"]
    expected = {
        "/api/sessions/{session_id}/debrief": {"get"},
        "/api/sessions/{session_id}/debrief/translate": {"post"},
        "/api/sessions/{session_id}/debrief/dictate": {"post"},
        "/api/sessions/{session_id}/documents": {"get", "post"},
    }
    for path, req_methods in expected.items():
        assert path in paths, f"Missing route: {path}"
        actual_methods = {m.lower() for m in paths[path].keys()}
        assert req_methods.issubset(actual_methods), f"Missing methods {req_methods} on {path} (got {actual_methods})"
