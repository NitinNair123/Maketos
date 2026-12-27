"""Unit and API tests for Sarvam Cowork Remote MCP (JSON-RPC 2.0) manifest, tools & Bearer auth."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.api.auth import auth_router
from app.api.cowork import router as cowork_router
from app.api.products import ensure_flagship_playbook_seeded, router as products_router
from app.api.sessions import router as sessions_router
from app.auth import ensure_default_accounts_seeded
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.engines.cowork_mcp import MCP_TOOLS, verify_cowork_auth
from app.main import app as main_app
from app.models.entities import CreditUsageLedger, Customer, ProactiveEvent, SimulationSession
from tests.auth_helpers import login_as_admin


def _get_test_app() -> FastAPI:
    """Use main_app when /api/cowork is mounted; otherwise test against a local FastAPI wrapper."""
    mounted_paths = {getattr(route, "path", "") for route in main_app.routes}
    if "/api/cowork/mcp" in mounted_paths and "/api/cowork/manifest" in mounted_paths:
        return main_app

    wrapper = FastAPI()
    wrapper.include_router(auth_router)
    wrapper.include_router(products_router)
    wrapper.include_router(sessions_router)
    wrapper.include_router(cowork_router)
    return wrapper


async def _ensure_db_ready() -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        await ensure_default_accounts_seeded(db)
        await ensure_flagship_playbook_seeded(db)


async def _count_cowork_telemetry() -> int:
    async with AsyncSessionLocal() as db:
        count = (
            await db.execute(
                select(func.coalesce(func.sum(CreditUsageLedger.units_used), 0)).where(
                    CreditUsageLedger.provider == "sarvam",
                    CreditUsageLedger.unit_type == "cowork_mcp_calls",
                )
            )
        ).scalar_one()
        return int(count or 0)


def test_verify_cowork_auth_helper():
    with patch.object(settings, "sarvam_cowork_mcp_secret", "cowork_secret_123", create=True):
        assert verify_cowork_auth("Bearer cowork_secret_123") is True
        assert verify_cowork_auth("bearer cowork_secret_123") is True
        assert verify_cowork_auth("Bearer wrong_token") is False
        assert verify_cowork_auth("Basic cowork_secret_123") is False
        assert verify_cowork_auth(None) is False
        assert verify_cowork_auth("") is False

    # Fail-closed when secret is empty/unset
    with patch.object(settings, "sarvam_cowork_mcp_secret", "", create=True):
        assert verify_cowork_auth(None) is False
        assert verify_cowork_auth("Bearer anything") is False


@pytest.mark.asyncio
async def test_cowork_manifest_initialize_tools_and_telemetry():
    await _ensure_db_ready()
    test_app = _get_test_app()
    before_calls = await _count_cowork_telemetry()

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Manifest requires auth
        unauth_res = await client.get("/api/cowork/manifest")
        assert unauth_res.status_code == 401

        await login_as_admin(client)

        # Create & complete a silent_dev session so real SQLite debrief/followup data exists (0 paid voice credits)
        products = (await client.get("/api/products")).json()
        assert products
        sess_res = await client.post(
            "/api/sessions",
            json={
                "product_id": products[0]["id"],
                "language_style": "hinglish",
                "difficulty": "medium",
                "voice_strategy": "silent_dev",
            },
        )
        assert sess_res.status_code == 200
        sid = sess_res.json()["session_id"]

        end_res = await client.post(f"/api/sessions/{sid}/end")
        assert end_res.status_code == 200

        # GET /api/cowork/manifest
        manifest_res = await client.get("/api/cowork/manifest")
        assert manifest_res.status_code == 200
        manifest = manifest_res.json()
        assert manifest["protocol"] == "mcp-jsonrpc-2.0"
        assert manifest["mcp_url"].endswith("/api/cowork/mcp")
        assert len(manifest["tools"]) == 4
        assert isinstance(manifest["secret_configured"], bool)
        assert len(manifest["prompts"]) == 2
        prompt_titles = {p["title"] for p in manifest["prompts"]}
        assert "Morning Sales Drill Brief" in prompt_titles
        assert "Post-Call CRM Follow-Up" in prompt_titles

        # initialize
        init_res = await client.post(
            "/api/cowork/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        assert init_res.status_code == 200
        init_body = init_res.json()
        assert init_body["id"] == 1
        assert init_body["result"]["protocolVersion"] == "2024-11-05"
        assert init_body["result"]["serverInfo"] == {
            "name": "pitchcraft-cowork-mcp",
            "version": "1.0.0",
        }
        assert init_body["result"]["capabilities"] == {"tools": {}}

        notice = await client.post("/api/cowork/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert notice.status_code == 202 and not notice.content
        ping = await client.post("/api/cowork/mcp", json={"jsonrpc": "2.0", "id": 7, "method": "ping"})
        assert ping.json()["result"] == {}

        # tools/list
        list_res = await client.post(
            "/api/cowork/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert list_res.status_code == 200
        listed_tools = list_res.json()["result"]["tools"]
        assert {t["name"] for t in listed_tools} == {t["name"] for t in MCP_TOOLS} == {
            "get_skill_mastery",
            "get_latest_debrief",
            "get_followup_recap",
            "recommend_next_drill",
        }

        # tools/call: get_skill_mastery
        r_mastery = await client.post(
            "/api/cowork/mcp",
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_skill_mastery", "arguments": {}}},
        )
        assert r_mastery.status_code == 200
        m_res = r_mastery.json()["result"]
        assert json.loads(m_res["content"][0]["text"]) == m_res["structuredContent"]
        m_data = m_res["structuredContent"]
        assert "overall_mastery" in m_data
        assert "level_title" in m_data
        assert "practice_streak_days" in m_data
        assert "weakest_skill" in m_data
        assert len(m_data["skills"]) == 5

        # tools/call: get_latest_debrief
        r_debrief = await client.post(
            "/api/cowork/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "get_latest_debrief", "arguments": {"session_id": sid}},
            },
        )
        assert r_debrief.status_code == 200
        d_data = r_debrief.json()["result"]["structuredContent"]
        assert d_data["has_debrief"] is True
        assert d_data["session_id"] == sid
        assert "outcome" in d_data
        assert "overall_score" in d_data
        assert "grade" in d_data
        assert "top_mistake" in d_data
        assert d_data["speech_summary"]

        # tools/call: get_followup_recap
        r_followup = await client.post(
            "/api/cowork/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "get_followup_recap", "arguments": {"session_id": sid}},
            },
        )
        assert r_followup.status_code == 200
        f_data = r_followup.json()["result"]["structuredContent"]
        assert f_data["has_followup"] is True
        assert f_data["whatsapp_recap"]
        assert f_data["email_subject"]
        assert f_data["email_body"]

        # tools/call: recommend_next_drill
        r_drill = await client.post(
            "/api/cowork/mcp",
            json={"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "recommend_next_drill", "arguments": {}}},
        )
        assert r_drill.status_code == 200
        dr_data = r_drill.json()["result"]["structuredContent"]
        for key in ("title", "skill_label", "archetype_override", "difficulty", "goal_tip"):
            assert dr_data.get(key)

        # Unknown method -> -32601
        r_bad_method = await client.post(
            "/api/cowork/mcp",
            json={"jsonrpc": "2.0", "id": 7, "method": "unknown/method", "params": {}},
        )
        assert r_bad_method.status_code == 200
        assert r_bad_method.json()["error"]["code"] == -32601

        # Unknown tool -> -32602
        r_bad_tool = await client.post(
            "/api/cowork/mcp",
            json={"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "does_not_exist"}},
        )
        assert r_bad_tool.status_code == 200
        assert r_bad_tool.json()["error"]["code"] == -32602

    after_calls = await _count_cowork_telemetry()
    # 6 valid MCP calls: initialize + tools/list + 4 tools/call
    assert after_calls - before_calls >= 6


@pytest.mark.asyncio
async def test_cowork_mcp_bearer_auth_enforcement():
    await _ensure_db_ready()
    test_app = _get_test_app()
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch.object(settings, "sarvam_cowork_mcp_secret", "mcp_secret_xyz", create=True):
            # Missing header -> 401
            r_missing = await client.post(
                "/api/cowork/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            )
            assert r_missing.status_code == 401

            # Wrong token -> 401
            r_wrong = await client.post(
                "/api/cowork/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                headers={"Authorization": "Bearer wrong-secret"},
            )
            assert r_wrong.status_code == 401

            # Correct token -> 200
            r_ok = await client.post(
                "/api/cowork/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                headers={"Authorization": "Bearer mcp_secret_xyz"},
            )
            assert r_ok.status_code == 200
            assert len(r_ok.json()["result"]["tools"]) == 4

        # Unset secret -> STILL 401 when no session cookie or valid Bearer token!
        with patch.object(settings, "sarvam_cowork_mcp_secret", "", create=True):
            r_unauth = await client.post(
                "/api/cowork/mcp",
                json={"jsonrpc": "2.0", "id": 2, "method": "initialize"},
            )
            assert r_unauth.status_code == 401

        # Authenticated session cookie -> 200 even when SARVAM_COWORK_MCP_SECRET is empty
        await login_as_admin(client)
        with patch.object(settings, "sarvam_cowork_mcp_secret", "", create=True):
            r_cookie_ok = await client.post(
                "/api/cowork/mcp",
                json={"jsonrpc": "2.0", "id": 3, "method": "initialize"},
            )
            assert r_cookie_ok.status_code == 200
            assert r_cookie_ok.json()["result"]["protocolVersion"] == "2024-11-05"


@pytest.mark.asyncio
async def test_cowork_session_actions_draft_persist_and_buyer_awareness():
    await _ensure_db_ready()
    test_app = _get_test_app()
    before_calls = await _count_cowork_telemetry()

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated calls rejected
        assert (
            await client.post(
                "/api/cowork/sessions/fake-id/action",
                json={"instruction": "Send brochure by email"},
            )
        ).status_code == 401
        assert (await client.get("/api/cowork/sessions/fake-id/actions")).status_code == 401

        await login_as_admin(client)

        products = (await client.get("/api/products")).json()
        assert products
        sess_res = await client.post(
            "/api/sessions",
            json={
                "product_id": products[0]["id"],
                "language_style": "hinglish",
                "difficulty": "medium",
                "voice_strategy": "silent_dev",
            },
        )
        assert sess_res.status_code == 200
        sid = sess_res.json()["session_id"]

        # Capture hidden buyer budget values so we can verify ZERO leak in LLM prompt & output
        async with AsyncSessionLocal() as db:
            sim_row = await db.get(SimulationSession, sid)
            assert sim_row is not None
            cust_row = await db.get(Customer, sim_row.customer_id)
            assert cust_row is not None
            ws = cust_row.world_state_json
            secret_tokens = [
                str(ws.get("truth", {}).get("true_budget")),
                str(ws.get("price", {}).get("hard_budget_cap")),
                str(ws.get("price", {}).get("current_reservation_price")),
            ]
            secret_tokens = [t for t in secret_tokens if t and t != "None"]
            customer_id = cust_row.id

        captured_prompts: list[str] = []

        async def _fake_generate(system_prompt: str, messages: list[dict[str, str]], **kwargs):
            captured_prompts.append(system_prompt + "\n" + json.dumps(messages))
            return "", "local_rule_fallback", 1

        with patch("app.engines.cowork_mcp.llm_router.generate", side_effect=_fake_generate):
            # 1) Email action
            r_email = await client.post(
                f"/api/cowork/sessions/{sid}/action",
                json={
                    "instruction": "Send a concise pricing & overview email",
                    "channel": "email",
                    "recipient_email": "buyer@example.com",
                },
            )
            assert r_email.status_code == 200
            email_data = r_email.json()
            assert email_data["channel"] == "email"
            assert email_data["recipient_email"] == "buyer@example.com"
            assert email_data["mailto_url"].startswith("mailto:buyer@example.com?")
            assert email_data["whatsapp_url"] is None
            assert email_data["ics_content"] is None
            assert email_data["buyer_notified"] is False
            assert email_data["provider"] == "local_rule_fallback"
            assert email_data["summary_for_buyer"]

            # 2) WhatsApp action (auto-inferred from instruction)
            r_wa = await client.post(
                f"/api/cowork/sessions/{sid}/action",
                json={"instruction": "Send a quick WhatsApp message with product highlights"},
            )
            assert r_wa.status_code == 200
            wa_data = r_wa.json()
            assert wa_data["channel"] == "whatsapp"
            assert wa_data["whatsapp_url"].startswith("https://wa.me/?text=")
            assert wa_data["mailto_url"] is None
            assert wa_data["buyer_notified"] is False

            # 3) Calendar action (auto-inferred from instruction)
            r_cal = await client.post(
                f"/api/cowork/sessions/{sid}/action",
                json={
                    "instruction": "Schedule a calendar meeting invite for a 15-minute demo tomorrow at 6 pm",
                    "recipient_email": "buyer@example.com",
                },
            )
            assert r_cal.status_code == 200
            cal_data = r_cal.json()
            assert cal_data["channel"] == "calendar"
            assert "BEGIN:VCALENDAR" in cal_data["ics_content"]
            assert "BEGIN:VEVENT" in cal_data["ics_content"]
            assert "ATTENDEE" in cal_data["ics_content"]
            assert cal_data["buyer_notified"] is False

        # Verify ZERO hidden buyer secret values leaked into LLM prompts or drafted bodies
        combined_text = "\n".join(captured_prompts) + "\n" + json.dumps([email_data, wa_data, cal_data])
        assert "true_budget" not in combined_text
        assert "hard_budget_cap" not in combined_text
        assert "current_reservation_price" not in combined_text

        # Drafts must never enter buyer memory
        async with AsyncSessionLocal() as db:
            events = (
                await db.execute(
                    select(ProactiveEvent).where(
                        ProactiveEvent.customer_id == customer_id,
                        ProactiveEvent.event_type.like("cowork_%"),
                    )
                )
            ).scalars().all()
            assert {e.event_type for e in events} == {
                "cowork_email",
                "cowork_whatsapp",
                "cowork_calendar",
            }
            refreshed_cust = await db.get(Customer, customer_id)
            claims = refreshed_cust.world_state_json.get("truth", {}).get("claims_made_to_rep", [])
            assert len(claims) <= 12
            assert not any("sent you a email via Cowork" in c for c in claims)
            assert not any("sent you a whatsapp via Cowork" in c for c in claims)
            assert not any("sent you a calendar via Cowork" in c for c in claims)

        # GET /api/cowork/sessions/{id}/actions lists all 3
        r_list = await client.get(f"/api/cowork/sessions/{sid}/actions")
        assert r_list.status_code == 200
        listed = r_list.json()
        assert len(listed) == 3
        assert {item["channel"] for item in listed} == {"email", "whatsapp", "calendar"}

    after_calls = await _count_cowork_telemetry()
    assert after_calls - before_calls >= 3


@pytest.mark.asyncio
async def test_practice_catalog_isolated_from_private_coaching():
    async with AsyncClient(transport=ASGITransport(app=_get_test_app()), base_url="http://test") as c:
        path = "/api/cowork/practice/mcp"
        async def rpc(method, **params):
            r = await c.post(path, json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1})
            return r.json()
        assert (await rpc("initialize", protocolVersion="2025-03-26"))["result"]["protocolVersion"] == "2025-03-26"
        tools = (await rpc("tools/list"))["result"]["tools"]
        assert [t["name"] for t in tools] == ["list_pitchcraft_drills"]
        catalog = (await c.get("/api/cowork/practice/drills")).json()
        assert len(catalog["drills"]) == 5
        assert all(set(d) == {"skill", "title", "goal", "difficulty"} for d in catalog["drills"])
        assert (await rpc("tools/call", name=tools[0]["name"]))["result"]["structuredContent"] == catalog
        for tool in MCP_TOOLS:
            assert "error" in await rpc("tools/call", name=tool["name"])
        assert "error" in await rpc("tools/call", name=tools[0]["name"], arguments={"user_id": "test"})
