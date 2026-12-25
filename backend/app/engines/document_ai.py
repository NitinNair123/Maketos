"""Sarvam Document AI (doc-ai/v1) Brochure & Pricing Sheet Parser for Product Playbooks."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path

from app.config import settings
from app.engines.llm_client import llm_router
from app.http_pool import get_shared_http_client

logger = logging.getLogger(__name__)

_SARVAM_DOC_AI_BASE = "https://api.sarvam.ai/doc-ai/v1"
_RICH_DOC_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
_PRICE_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(k|lakh|lac)?", re.I)


def _extract_markdown_from_results(payload: object) -> str:
    """Best-effort extraction of text/markdown from Sarvam Document AI results JSON."""
    if isinstance(payload, str):
        return payload.strip()
    if not isinstance(payload, dict):
        return ""
    for key in ("markdown", "content", "text", "md"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    pages = payload.get("pages")
    if isinstance(pages, list):
        parts: list[str] = []
        for p in pages:
            if isinstance(p, str) and p.strip():
                parts.append(p.strip())
            elif isinstance(p, dict):
                txt = p.get("markdown") or p.get("text") or p.get("content") or ""
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt.strip())
        if parts:
            return "\n\n".join(parts)
    for nested_key in ("result", "results", "data", "output"):
        if nested_key in payload and payload[nested_key] is not None:
            inner = _extract_markdown_from_results(payload[nested_key])
            if inner:
                return inner
    return ""


def _local_text_fallback(file_bytes: bytes, filename: str) -> str:
    """Safe offline/text fallback when file is plain text/markdown or Sarvam Doc AI is unreachable."""
    ext = Path(filename or "").suffix.lower()
    if ext in {".txt", ".md", ".csv", ".json"}:
        return file_bytes.decode("utf-8", errors="ignore").strip()
    # Best-effort printable ASCII/UTF-8 extraction for binary PDFs when offline
    decoded = file_bytes.decode("utf-8", errors="ignore")
    cleaned = re.sub(r"[^\x09\x0a\x0d\x20-\x7e\u0900-\u0d7f₹]+", " ", decoded)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:4000]


async def parse_document_with_sarvam(
    file_bytes: bytes,
    filename: str,
    content_type: str = "application/pdf",
) -> tuple[str, str]:
    """Parse an uploaded brochure/pricing sheet via Sarvam Document AI (with safe fallback).

    Returns (extracted_text, provider_used) where provider_used is "sarvam_doc_ai" or "local_text_fallback".
    """
    ext = Path(filename or "document.pdf").suffix.lower()
    api_key = settings.sarvam_api_key.strip()

    if api_key and ext in _RICH_DOC_EXTS and file_bytes:
        headers = {"api-subscription-key": api_key}
        client = get_shared_http_client()
        try:
            submit_resp = await client.post(
                f"{_SARVAM_DOC_AI_BASE}/job/parse",
                headers=headers,
                files={"file": (filename or "brochure.pdf", file_bytes, content_type or "application/pdf")},
                data={"output_format": "md"},
                timeout=20.0,
            )
            submit_resp.raise_for_status()
            submit_data = submit_resp.json()
            job_id = submit_data.get("job_id")
            if job_id:
                status = str(submit_data.get("status") or "").lower()
                for _ in range(16):
                    if status in ("completed", "done", "succeeded"):
                        break
                    if status in ("failed", "error", "cancelled"):
                        raise RuntimeError(f"Sarvam Document AI job {job_id} failed ({status})")
                    await asyncio.sleep(1.5)
                    st_resp = await client.get(
                        f"{_SARVAM_DOC_AI_BASE}/job/{job_id}/status",
                        headers=headers,
                        timeout=10.0,
                    )
                    st_resp.raise_for_status()
                    status = str(st_resp.json().get("status") or "").lower()

                if status in ("completed", "done", "succeeded"):
                    res_resp = await client.get(
                        f"{_SARVAM_DOC_AI_BASE}/job/{job_id}/results",
                        headers=headers,
                        timeout=15.0,
                    )
                    res_resp.raise_for_status()
                    text = _extract_markdown_from_results(res_resp.json())
                    if text:
                        return text, "sarvam_doc_ai"
        except Exception as exc:
            logger.warning("Sarvam Document AI parse failed (%s); falling back to local text extraction", exc)

    return _local_text_fallback(file_bytes, filename), "local_text_fallback"


def _regex_extract_product_fields(doc_text: str, filename: str) -> dict:
    """Deterministic fallback extractor for brochures/pricing sheets."""
    lines = [re.sub(r"^[#*\-\s]+", "", ln).strip() for ln in (doc_text or "").splitlines() if ln.strip()]
    stem = Path(filename or "Custom Product").stem.replace("_", " ").replace("-", " ").strip().title()
    name = lines[0][:100] if lines and 2 <= len(lines[0]) <= 100 else (stem or "Imported Product")

    selling_price = 25000.0
    m = _PRICE_RE.search(doc_text or "")
    if m:
        raw_num = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        if unit in ("lakh", "lac"):
            raw_num *= 100_000.0
        elif unit == "k":
            raw_num *= 1_000.0
        if raw_num > 0:
            selling_price = float(round(raw_num, 2))

    summary_lines = [ln for ln in lines[1:5] if len(ln) >= 10]
    short_desc = " ".join(summary_lines)[:400] if summary_lines else (doc_text[:300] or f"Imported from {filename}")
    usp_line = ""
    for ln in lines:
        if any(k in ln.lower() for k in ("refund", "guarantee", "sla", "mentor", "trial", "support", "roi", "proven", "live")):
            usp_line = ln[:260]
            break

    return {
        "name": name,
        "category": "Custom Product",
        "selling_price": selling_price,
        "short_description": short_desc if len(short_desc) >= 8 else f"Product imported from {filename}",
        "key_usp_or_proof": usp_line,
        "main_competitor_name": "Cheaper Market Alternative",
        "main_competitor_price": None,
    }


async def extract_product_fields_from_document(doc_text: str, filename: str) -> tuple[dict, str]:
    """Convert raw parsed brochure text into structured Playbook fields via LLM + regex fallback."""
    base = _regex_extract_product_fields(doc_text, filename)
    snippet = (doc_text or "").strip()[:3500]
    if len(snippet) < 20:
        return base, "local_rule_fallback"

    sys_prompt = (
        "Extract structured sales-playbook product fields from this brochure/pricing-sheet text. "
        "Return strict JSON with keys: name (str), category (str), selling_price (number in INR), "
        "short_description (str, 1-2 crisp sentences), key_usp_or_proof (str), "
        "main_competitor_name (str), main_competitor_price (number or null). "
        "Do not invent facts not present in the document; use null for missing competitor price."
    )
    tf_model = settings.sarvam_token_factory_model.strip() if settings.sarvam_api_key.strip() else None
    raw, provider, _ = await llm_router.generate(
        system_prompt=sys_prompt,
        messages=[{"role": "user", "content": snippet}],
        json_mode=True,
        max_tokens=360,
        temperature=0.1,
        model_override=tf_model,
    )
    if provider == "local_rule_fallback":
        return base, provider

    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return base, "local_rule_fallback"
        price_val = parsed.get("selling_price")
        try:
            selling_price = float(price_val) if price_val is not None and float(price_val) > 0 else base["selling_price"]
        except Exception:
            selling_price = base["selling_price"]
        comp_price_raw = parsed.get("main_competitor_price")
        comp_price = None
        if comp_price_raw is not None:
            try:
                cp = float(comp_price_raw)
                if cp > 0:
                    comp_price = cp
            except Exception:
                comp_price = None
        return (
            {
                "name": str(parsed.get("name") or base["name"]).strip()[:180],
                "category": str(parsed.get("category") or base["category"]).strip()[:80],
                "selling_price": selling_price,
                "short_description": str(parsed.get("short_description") or base["short_description"]).strip()[:1500],
                "key_usp_or_proof": str(parsed.get("key_usp_or_proof") or base["key_usp_or_proof"]).strip()[:800],
                "main_competitor_name": str(
                    parsed.get("main_competitor_name") or base["main_competitor_name"]
                ).strip()[:120],
                "main_competitor_price": comp_price,
            },
            provider,
        )
    except Exception:
        return base, "local_rule_fallback"
