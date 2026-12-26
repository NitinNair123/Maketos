"""Tests for DB composite indexes, skill_progression TTL cache, SSE-safe GZip, and import cycle elimination."""

import ast
import gzip
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.database import AsyncSessionLocal, init_db
from app.engines.generator_engine import generate_customer_world_state
from app.engines.skill_progression import (
    _SKILL_SUMMARY_CACHE,
    _score_session_skills,
    compute_skill_summary,
    invalidate_skill_summary_cache,
)
from app.security import SafeGZipMiddleware


@pytest.mark.asyncio
async def test_composite_sqlite_indexes_exist():
    await init_db()
    expected = {
        "ix_ledger_user_prov_unit_created",
        "ix_ledger_session",
        "ix_sessions_user_status_ended",
        "ix_turns_session_idx",
    }
    async with AsyncSessionLocal() as db:
        res = await db.execute(text("SELECT name FROM sqlite_master WHERE type='index'"))
        existing = {row[0] for row in res.fetchall()}
    missing = expected - existing
    assert not missing, f"Missing composite SQLite indexes: {sorted(missing)}"


@pytest.mark.asyncio
async def test_compute_skill_summary_cache_hit_and_invalidation():
    invalidate_skill_summary_cache()
    user_id = "cache-test-user-001"

    empty_res = MagicMock()
    empty_res.all.return_value = []
    mock_db = MagicMock()
    mock_db.execute = AsyncMock(return_value=empty_res)

    first = await compute_skill_summary(mock_db, user_id)
    assert first["completed_sessions"] == 0
    assert mock_db.execute.await_count == 1
    assert user_id in _SKILL_SUMMARY_CACHE

    # Mutating returned payload must not corrupt cached entry
    first["completed_sessions"] = 999

    # Cache hit: DB execute must NOT be called again
    second = await compute_skill_summary(mock_db, user_id)
    assert second["completed_sessions"] == 0
    assert mock_db.execute.await_count == 1

    # Invalidate single user -> next call hits DB again
    invalidate_skill_summary_cache(user_id)
    assert user_id not in _SKILL_SUMMARY_CACHE
    third = await compute_skill_summary(mock_db, user_id)
    assert third["completed_sessions"] == 0
    assert mock_db.execute.await_count == 2

    invalidate_skill_summary_cache()


def test_score_session_skills_supports_lightweight_namespace():
    state = generate_customer_world_state(
        product_name="CRM Suite",
        selling_price=50000.0,
        verified_facts={"common_misconceptions": ["Too slow to onboard"]},
        difficulty="medium",
        language_style="hinglish",
        archetype_override="quality_skeptic",
        voice_strategy_override="silent_dev",
    )
    rep_turns = [
        SimpleNamespace(
            transcript="What is your biggest bottleneck today?",
            rubric_tags_json=["asked_relevant_discovery_question"],
        ),
        SimpleNamespace(
            transcript="Would onboarding in 48 hours help your team?",
            rubric_tags_json=[],
        ),
    ]
    scores = _score_session_skills(state, rep_turns, "in_progress")
    assert set(scores.keys()) == {
        "discovery",
        "value_framing",
        "objection_handling",
        "price_defense",
        "ethical_closing",
    }
    assert all(0 <= v <= 100 for v in scores.values())


@pytest.mark.asyncio
async def test_safe_gzip_compresses_large_json_and_skips_sse():
    mini_app = FastAPI()
    mini_app.add_middleware(SafeGZipMiddleware, min_size=512)

    @mini_app.get("/large-json")
    async def large_json():
        return JSONResponse({"payload": "sales-sim-ai-" * 120})

    @mini_app.get("/small-json")
    async def small_json():
        return JSONResponse({"ok": True})

    @mini_app.get("/stream")
    async def sse_stream():
        async def gen():
            for i in range(25):
                yield f"event: text_delta\ndata: {{\"i\": {i}, \"msg\": \"{'x' * 60}\"}}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    transport = ASGITransport(app=mini_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Large JSON with gzip Accept-Encoding -> compressed
        r_large = await client.get("/large-json", headers={"Accept-Encoding": "gzip"})
        assert r_large.status_code == 200
        assert r_large.headers.get("content-encoding") == "gzip"
        assert "accept-encoding" in (r_large.headers.get("vary") or "").lower()
        assert "sales-sim-ai-" in r_large.json()["payload"]

        # Verify raw bytes are genuine gzip (httpx auto-decompresses, so test ASGI directly for raw check)
        # Small JSON -> NOT compressed
        r_small = await client.get("/small-json", headers={"Accept-Encoding": "gzip"})
        assert r_small.status_code == 200
        assert r_small.headers.get("content-encoding") is None
        assert r_small.json() == {"ok": True}

        # SSE stream -> NEVER compressed
        r_sse = await client.get("/stream", headers={"Accept-Encoding": "gzip"})
        assert r_sse.status_code == 200
        assert r_sse.headers.get("content-encoding") is None
        assert "text/event-stream" in (r_sse.headers.get("content-type") or "")
        assert "event: text_delta" in r_sse.text

    # Direct ASGI raw-header check proving gzip actually reduces wire bytes
    messages = []

    async def _recv():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(msg):
        messages.append(msg)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/large-json",
        "headers": [(b"accept-encoding", b"gzip")],
        "query_string": b"",
    }
    await mini_app(scope, _recv, _send)
    start_headers = dict(messages[0]["headers"])
    raw_body = messages[1]["body"]
    assert start_headers.get(b"content-encoding") == b"gzip"
    assert len(gzip.decompress(raw_body)) > len(raw_body)


def test_sessions_debrief_has_zero_imports_from_app_api_sessions():
    debrief_path = Path(__file__).resolve().parents[1] / "app" / "api" / "sessions_debrief.py"
    source = debrief_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(debrief_path))

    offending = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "app.api.sessions" or alias.name.startswith("app.api.sessions."):
                    offending.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "app.api.sessions" or mod.startswith("app.api.sessions."):
                offending.append(f"line {node.lineno}: from {mod} import ...")
            elif mod == "app.api":
                for alias in node.names:
                    if alias.name == "sessions":
                        offending.append(f"line {node.lineno}: from app.api import sessions")

    assert not offending, f"Found circular imports in sessions_debrief.py: {offending}"
