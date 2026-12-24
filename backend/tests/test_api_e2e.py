import pytest
from httpx import ASGITransport, AsyncClient
from app.database import init_db
from app.main import app
from tests.auth_helpers import login_as_admin


@pytest.mark.asyncio
async def test_full_call_lifecycle_and_dpdp_delete():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)
        # 1. List products (auto-seeds JEE playbook)
        prods = (await client.get("/api/products")).json()
        assert len(prods) >= 1
        jee_id = prods[0]["id"]

        # 2. Start session in silent_dev mode (0 credits)
        start_resp = await client.post(
            "/api/sessions",
            json={
                "product_id": jee_id,
                "difficulty": "medium",
                "language_style": "hinglish",
                "lead_info_level": "basic",
                "voice_strategy": "silent_dev",
                "archetype_override": "quality_skeptic",
            },
        )
        assert start_resp.status_code == 200
        session_data = start_resp.json()
        sid = session_data["session_id"]
        pinned_id = session_data["pinned_voice"]["voice_id"]
        assert "true_budget" not in str(session_data)

        # 3. Execute 2 turns and verify voice stays pinned & premature discount is caught
        t1 = await client.post(
            f"/api/sessions/{sid}/turn",
            data={
                "transcript": "Hi! What is your biggest concern with online JEE coaching right now?",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert t1.status_code == 200
        assert t1.json()["customer_turn"]["pinned_voice_id"] == pinned_id

        t2 = await client.post(
            f"/api/sessions/{sid}/turn",
            data={
                "transcript": "Special offer—I'll drop the fee to ₹15,000 right now!",
                "silent_dev": "true",
                "sync_rubric_for_test": "true",
            },
        )
        assert t2.status_code == 200
        assert t2.json()["trainee_turn"]["detected_price_offer"] == 15000.0

        # 4. End call & inspect 4-part Behind-the-Curtain Debrief
        debrief_resp = await client.post(f"/api/sessions/{sid}/end")
        assert debrief_resp.status_code == 200
        report = debrief_resp.json()
        assert "behind_the_curtain" in report
        assert "what_went_well" in report
        assert "mistakes_and_missed_opportunities" in report
        assert "what_to_say_instead" in report
        assert report["behind_the_curtain"]["budget_reality_vs_claim"]["lowest_price_you_offered"] == 15000.0

        # 5. DPDP 1-click session purge
        del_resp = await client.delete(f"/api/sessions/{sid}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True
        missing = await client.get(f"/api/sessions/{sid}")
        assert missing.status_code == 404
