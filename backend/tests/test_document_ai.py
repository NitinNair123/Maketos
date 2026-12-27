"""Unit & API tests for Sarvam Document AI brochure ingestion."""

from unittest.mock import MagicMock, patch
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.engines.document_ai import parse_document_with_sarvam
from app.main import app
from tests.auth_helpers import login_as_admin


@pytest.mark.asyncio
async def test_sarvam_document_ai_parse_poll_results_mocked():
    post_resp = MagicMock()
    post_resp.status_code = 200
    post_resp.raise_for_status = MagicMock()
    post_resp.json = MagicMock(return_value={"job_id": "job-123", "status": "pending"})

    status_resp = MagicMock()
    status_resp.status_code = 200
    status_resp.raise_for_status = MagicMock()
    status_resp.json = MagicMock(return_value={"job_id": "job-123", "status": "completed"})

    results_resp = MagicMock()
    results_resp.status_code = 200
    results_resp.raise_for_status = MagicMock()
    results_resp.json = MagicMock(
        return_value={"pages": [{"markdown": "# Acme CRM Pro\nPrice: ₹45,000/year\n14-day free trial."}]}
    )

    fake_client = MagicMock()

    async def fake_post(url, headers=None, files=None, data=None, timeout=None):
        assert "/doc-ai/v1/job/parse" in url
        return post_resp

    async def fake_get(url, headers=None, timeout=None):
        if url.endswith("/status"):
            return status_resp
        assert url.endswith("/results")
        return results_resp

    fake_client.post = fake_post
    fake_client.get = fake_get

    with (
        patch.object(settings, "sarvam_api_key", "test-key"),
        patch("app.engines.document_ai.get_shared_http_client", return_value=fake_client),
        patch("app.engines.document_ai.asyncio.sleep", return_value=None),
    ):
        text, provider = await parse_document_with_sarvam(b"%PDF-1.4 fake", "brochure.pdf", "application/pdf")

    assert provider == "sarvam_doc_ai"
    assert "Acme CRM Pro" in text
    assert "45,000" in text


@pytest.mark.asyncio
async def test_document_parse_endpoint_and_system_status_doc_ai():
    sample_doc = (
        b"CloudDesk AI Support\n"
        b"Automated omnichannel helpdesk for Indian SMB teams.\n"
        b"Annual pricing: Rs. 18,000 per year.\n"
        b"Includes 14-day free trial and dedicated onboarding SLA.\n"
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await login_as_admin(client)

        st = await client.get("/api/system/status")
        assert st.status_code == 200
        assert st.json()["sarvam_models"]["doc_ai"] == "doc-ai/v1"

        resp = await client.post(
            "/api/products/document/parse",
            files={"file": ("clouddesk.txt", sample_doc, "text/plain")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["provider"] == "local_text_fallback"
        suggested = data["suggested_product"]
        assert "CloudDesk" in suggested["name"]
        assert suggested["selling_price"] == 18000.0


def test_document_ai_nested_blocks_and_binary_failure():
    from app.engines.document_ai import _extract_markdown_from_results, _local_text_fallback
    result = {"documents": [{"pages": [{"blocks": [
        {"text": "INR 24000", "reading_order": 2}, {"text": "Course", "reading_order": 1}
    ]}, {"blocks": [{"text": "Refunds within 14 days"}]}]}]}
    assert _extract_markdown_from_results(result) == "Course\nINR 24000\n\nRefunds within 14 days"
    assert _local_text_fallback(b"%PDF-1.4 /Pages", "course.pdf") == ""
