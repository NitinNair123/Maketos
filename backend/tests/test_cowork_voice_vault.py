"""Tests for Cowork shared document vault, path-traversal safety, matcher & live voice-command endpoint."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.engines.cowork_vault import (
    is_cowork_wake_command,
    list_shared_vault_docs,
    match_vault_docs,
    read_vault_doc_text,
    strip_cowork_wake_phrase,
)
from app.main import app
from app.models.entities import Customer, ProactiveEvent, SessionDocument, SessionTurn
from tests.auth_helpers import login_as_admin


def test_vault_docs_present_and_path_traversal_blocked():
    docs = list_shared_vault_docs()
    assert len(docs) == 7
    names = {d["filename"] for d in docs}
    assert "shieldpay_smart_pos_pricing_and_settlement.txt" in names
    assert "flowsync_vs_tally_comparison_sheet.txt" in names
    assert "rankboost_2025_results_and_case_studies.txt" in names

    with pytest.raises(ValueError):
        read_vault_doc_text("../config.py")
    with pytest.raises(ValueError):
        read_vault_doc_text("..\\app\\config.py")


def test_wake_phrase_stripping_and_doc_matching():
    assert is_cowork_wake_command("Hey Cowork, share the pricing doc") is True
    assert is_cowork_wake_command("ok co-work send security sheet") is True
    assert is_cowork_wake_command("Cowork share ROI guide") is True
    assert is_cowork_wake_command("My coworker uses Razorpay") is False
    assert is_cowork_wake_command("Let's work together on pricing") is False

    assert strip_cowork_wake_phrase("Hey Cowork, please share the pricing doc") == "please share the pricing doc"
    assert strip_cowork_wake_phrase("ok cowork share refund policy") == "share refund policy"

    m1 = match_vault_docs("share ShieldPay pricing and settlement details", product_name="ShieldPay Smart POS", top_k=1)
    assert m1[0]["filename"] == "shieldpay_smart_pos_pricing_and_settlement.txt"

    m2 = match_vault_docs("send the 2025 results and dropper case studies", product_name="RankBoost Live", top_k=1)
    assert m2[0]["filename"] == "rankboost_2025_results_and_case_studies.txt"

    m3 = match_vault_docs("share the Tally Prime comparison sheet", product_name="FlowSync Ops CRM", top_k=1)
    assert m3[0]["filename"] == "flowsync_vs_tally_comparison_sheet.txt"


@pytest.mark.asyncio
async def test_cowork_voice_command_shares_vault_doc_to_rag_and_notifies_buyer():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)

        vault_res = await client.get("/api/cowork/vault/docs")
        assert vault_res.status_code == 200
        assert len(vault_res.json()["docs"]) == 7

        products = (await client.get("/api/products")).json()
        shield = next(p for p in products if "shieldpay" in p["name"].lower())
        sess = (
            await client.post(
                "/api/sessions",
                json={
                    "product_id": shield["id"],
                    "language_style": "hinglish",
                    "difficulty": "medium",
                    "voice_strategy": "silent_dev",
                    "call_type": "cold_call",
                },
            )
        ).json()
        sid = sess["session_id"]

        res = await client.post(
            f"/api/cowork/sessions/{sid}/voice-command",
            data={
                "transcript": "Hey Cowork please share the ShieldPay pricing and settlement doc with the client",
                "channel": "email",
                "recipient_email": "merchant@example.com",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["buyer_notified"] is True
        assert body["matched_docs"][0]["filename"] == "shieldpay_smart_pos_pricing_and_settlement.txt"
        assert len(body["shared_rag_docs"]) == 1
        assert body["action"]["channel"] == "email"
        assert "shieldpay_smart_pos_pricing_and_settlement.txt" in body["action"]["shared_files"]

        async with AsyncSessionLocal() as db:
            rag_rows = (
                await db.execute(select(SessionDocument).where(SessionDocument.session_id == sid))
            ).scalars().all()
            assert len(rag_rows) == 1
            assert rag_rows[0].parser_provider == "cowork_vault"

            ev_rows = (
                await db.execute(select(ProactiveEvent).where(ProactiveEvent.id == body["action"]["id"]))
            ).scalars().all()
            assert len(ev_rows) == 1

            cust = (
                await db.execute(select(Customer).where(Customer.id == ev_rows[0].customer_id))
            ).scalar_one()
            claims = (cust.world_state_json.get("truth") or {}).get("claims_made_to_rep") or []
            assert not any("shieldpay_smart_pos_pricing_and_settlement.txt" in c for c in claims)


@pytest.mark.asyncio
async def test_turn_stream_intercepts_hands_free_hey_cowork_without_buyer_turn():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)

        products = (await client.get("/api/products")).json()
        shield = next(p for p in products if "shieldpay" in p["name"].lower())
        sess = (
            await client.post(
                "/api/sessions",
                json={
                    "product_id": shield["id"],
                    "language_style": "hinglish",
                    "difficulty": "medium",
                    "voice_strategy": "silent_dev",
                    "call_type": "cold_call",
                },
            )
        ).json()
        sid = sess["session_id"]

        async with AsyncSessionLocal() as db:
            turns_before = (
                await db.execute(select(SessionTurn).where(SessionTurn.session_id == sid))
            ).scalars().all()
            count_before = len(turns_before)

        res = await client.post(
            f"/api/sessions/{sid}/turn/stream",
            data={
                "transcript": "Hey Cowork, please share the ShieldPay pricing sheet",
                "silent_dev": "true",
            },
        )
        assert res.status_code == 200
        body = res.text
        assert "event: cowork_command" in body
        assert "event: done" in body
        assert '"cowork_intercepted": true' in body
        assert "shieldpay_smart_pos_pricing_and_settlement.txt" in body

        async with AsyncSessionLocal() as db:
            turns_after = (
                await db.execute(select(SessionTurn).where(SessionTurn.session_id == sid))
            ).scalars().all()
            assert len(turns_after) == count_before

            rag_rows = (
                await db.execute(select(SessionDocument).where(SessionDocument.session_id == sid))
            ).scalars().all()
            assert len(rag_rows) == 1
            assert rag_rows[0].filename == "shieldpay_smart_pos_pricing_and_settlement.txt"


@pytest.mark.asyncio
async def test_calendar_and_private_intents_do_not_share():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await login_as_admin(client)
        product = (await client.get("/api/products")).json()[0]
        sid = (await client.post("/api/sessions", json={
            "product_id": product["id"], "language_style": "english", "difficulty": "medium",
            "voice_strategy": "silent_dev", "call_type": "cold_call",
        })).json()["session_id"]
        url = f"/api/cowork/sessions/{sid}"
        for phrase in ("do not share pricing", "share unicorn manual", "schedule a demo tomorrow at six"):
            assert (await client.post(url+"/voice-command", data={"transcript": phrase})).status_code == 422
        assert (await client.get(url+"/actions")).json() == []
        for phrase, expected in (("schedule a 15-minute demo tomorrow at 6 pm", "123000Z"),
                                 ("actually, make it 7 pm", "133000Z"), ("cancel that", None)):
            res = await client.post(url+"/voice-command", data={"transcript": "Hey Cowork, "+phrase})
            assert res.status_code == 200, res.text
            action = res.json()["action"]
            assert not action["buyer_notified"] and not res.json()["matched_docs"]
            if expected:
                assert expected in action["ics_content"] and action["minutes"] == 15
            else:
                assert action["status"] == "cancelled" and not action["ics_content"]
        assert len((await client.get(url+"/actions")).json()) == 1
        private = await client.post(url+"/action", json={"instruction": "What did he say about budget?"})
        assert private.json()["status"] == "private"
        assert len((await client.get(url+"/actions")).json()) == 1
