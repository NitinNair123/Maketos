"""Products & Playbooks API: Built-in ₹25k JEE Playbook + Quick Custom Product + Hybrid AI Onboarding."""

import json
import re
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import enforce_custom_product_quota, get_current_user, is_admin_user
from app.config import settings
from app.database import get_db
from app.engines.document_ai import extract_product_fields_from_document, parse_document_with_sarvam
from app.engines.llm_client import llm_router
from app.engines.playbooks import BUILTIN_PLAYBOOKS, FLAGSHIP_JEE_PLAYBOOK
from app.models.entities import Product, User
from app.security import onboarding_limiter
from app.voice.router import log_credit_usage

router = APIRouter(prefix="/api/products", tags=["products"])
MAX_DOC_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB safety limit


@router.post("/document/parse")
async def parse_product_brochure_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Parse a PDF brochure, image, or pricing sheet via Sarvam Document AI (doc-ai/v1) to pre-fill a product playbook."""
    onboarding_limiter.hit_or_raise(f"doc:{current_user.id}")
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_DOC_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Document exceeds 10 MB limit")
        chunks.append(chunk)
    raw_bytes = b"".join(chunks)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded document is empty")

    filename = file.filename or "brochure.pdf"
    content_type = file.content_type or "application/pdf"
    extracted_text, doc_provider = await parse_document_with_sarvam(raw_bytes, filename, content_type)
    if not extracted_text.strip():
        raise HTTPException(status_code=422, detail="No readable text found. Retry with a clearer document or plain text.")
    if doc_provider == "sarvam_doc_ai":
        await log_credit_usage(db, "sarvam", "doc_ai_pages", 1, user_id=current_user.id)
        await db.commit()

    suggested, extract_provider = await extract_product_fields_from_document(extracted_text, filename)
    if extract_provider != "local_rule_fallback":
        await log_credit_usage(db, extract_provider, "turns", 1, user_id=current_user.id)
        await db.commit()

    return {
        "filename": filename,
        "provider": doc_provider,
        "extract_provider": extract_provider,
        "extracted_text_preview": extracted_text[:400],
        "suggested_product": suggested,
    }

_COMP_PRICE_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*([\d,]{2,9})(?:\s*k\b|\s*(?:hazaar|thousand)\b|\s*(?:lakh|lac)\b)?",
    re.I,
)


def _clean_text(value: str) -> str:
    return re.sub(r"[\r\n\t]+", " ", value or "").strip()


def _default_comp_price(selling_price: float) -> float:
    raw = selling_price * 0.65
    if selling_price >= 5000:
        return max(100.0, float(round(raw, -2)))
    if selling_price >= 500:
        return max(50.0, float(round(raw / 50.0) * 50))
    return max(1.0, float(round(raw)))


def _parse_competitor_from_answer(answer: str, selling_price: float) -> tuple[str, float | None]:
    """Extract competitor name and optional price from a free-text user answer like 'Zoho Basic at ₹24,000'."""
    cleaned = _clean_text(answer)
    if not cleaned:
        return "", None

    price_val: float | None = None
    k_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d{1,4}(?:\.\d+)?)\s*k\b", cleaned, re.I)
    lakh_match = re.search(r"(\d{1,2}(?:\.\d+)?)\s*(?:lakh|lac|lakhs)\b", cleaned, re.I)
    rupee_match = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]{2,9})", cleaned, re.I)
    plain_match = re.search(r"\b(\d[\d,]{2,8})\b", cleaned)

    if lakh_match:
        price_val = float(lakh_match.group(1)) * 100_000.0
    elif k_match:
        price_val = float(k_match.group(1)) * 1000.0
    elif rupee_match:
        price_val = float(rupee_match.group(1).replace(",", ""))
    elif plain_match:
        price_val = float(plain_match.group(1).replace(",", ""))

    if price_val is not None and (price_val <= 0 or price_val > selling_price * 20):
        price_val = None

    # Strip price phrase to get clean competitor name
    name_part = re.split(r"\b(?:at|around|charges?|costs?|for|@)\b|₹|rs\.?|\(|\d", cleaned, maxsplit=1, flags=re.I)[0]
    name_part = name_part.strip(" ,.-—:")
    if len(name_part) < 2:
        name_part = cleaned[:60]
    return name_part[:80], price_val


async def ensure_flagship_playbook_seeded(db: AsyncSession) -> None:
    res = await db.execute(select(Product.name).where(Product.is_builtin_template.is_(True)))
    existing_names = {name for name in res.scalars().all() if name}
    added = False
    for playbook in BUILTIN_PLAYBOOKS:
        if playbook["name"] not in existing_names:
            db.add(Product(**playbook))
            existing_names.add(playbook["name"])
            added = True
    if added:
        await db.commit()


class QuickCustomProductRequest(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    category: str = Field(default="Custom Product", max_length=80)
    selling_price: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    short_description: str = Field(min_length=8, max_length=1500)
    target_buyer_summary: str = Field(
        default="Indian retail or SMB decision-maker evaluating value vs cost",
        max_length=500,
    )
    key_usp_or_proof: str = Field(default="", max_length=800)
    main_competitor_name: str = Field(default="Cheaper Market Alternative", max_length=120)
    main_competitor_price: float | None = Field(default=None, gt=0, le=100_000_000, allow_inf_nan=False)


class ProductOnboardingQuestionsRequest(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    selling_price: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    short_description: str = Field(min_length=8, max_length=1500)
    category: str = Field(default="Custom Product", max_length=80)


class OnboardingAnswerItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=400)
    answer: str = Field(default="", max_length=1000)


class ProductOnboardingFinalizeRequest(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    selling_price: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    short_description: str = Field(min_length=8, max_length=1500)
    category: str = Field(default="Custom Product", max_length=80)
    target_buyer_summary: str = Field(default="", max_length=500)
    answers: list[OnboardingAnswerItem] = Field(default_factory=list)


def _fallback_onboarding_questions(name: str, price: float, category: str) -> list[dict]:
    price_str = f"₹{int(round(price)):,}"
    return [
        {
            "id": "competitor",
            "question": f"Which main competitor or alternative do prospects compare {name} against, and at roughly what price?",
            "placeholder": "e.g., Zoho Basic at ₹24,000 or local vendors at ₹8,000",
            "fact_key": "competitors",
        },
        {
            "id": "proof_usp",
            "question": f"What concrete proof, measurable result, or differentiator justifies {name}'s {price_str} price?",
            "placeholder": "e.g., Dedicated onboarding in 7 days, 99.9% SLA, or verified client metrics",
            "fact_key": "key_usp",
        },
        {
            "id": "risk_reversal",
            "question": f"What refund policy, trial/pilot, or EMI option reduces a {category} buyer's risk?",
            "placeholder": "e.g., 14-day full refund, 7-day free pilot, or monthly no-cost EMI",
            "fact_key": "risk_reversal",
        },
        {
            "id": "top_objection",
            "question": f"What is the #1 skeptical objection or misconception prospects raise on {name} sales calls?",
            "placeholder": "e.g., 'Support drops after payment' or 'Our current manual process works fine'",
            "fact_key": "common_misconceptions",
        },
    ]


@router.post("/onboarding/questions")
async def generate_product_onboarding_questions(
    body: ProductOnboardingQuestionsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Step 1 of Hybrid Product Onboarding: returns 3-4 tailored questions to separate verified facts from AI assumptions."""
    onboarding_limiter.hit_or_raise(f"onboard:{current_user.id}")
    clean_name = _clean_text(body.name)
    clean_cat = _clean_text(body.category) or "Custom Product"
    clean_desc = _clean_text(body.short_description)
    fallback_qs = _fallback_onboarding_questions(clean_name, body.selling_price, clean_cat)

    sys_prompt = (
        "You are onboarding a salesperson's custom product into a sales-call simulator. "
        "Generate 4 concise, practical follow-up questions tailored specifically to their product so we can separate "
        "VERIFIED facts (what the seller confirms) from AI-inferred assumptions. "
        "Cover these exact 4 ids: competitor, proof_usp, risk_reversal, top_objection. "
        'Return strict JSON: {"questions": [{"id": str, "question": str, "placeholder": str, "fact_key": str}]}'
    )
    user_msg = (
        f"Product Name: {clean_name}\n"
        f"Category: {clean_cat}\n"
        f"Price: ₹{int(round(body.selling_price)):,}\n"
        f"Description: {clean_desc}"
    )

    tf_model = settings.sarvam_token_factory_model.strip() if settings.sarvam_api_key.strip() else None
    raw, provider, _ = await llm_router.generate(
        system_prompt=sys_prompt,
        messages=[{"role": "user", "content": user_msg}],
        json_mode=True,
        max_tokens=520,
        temperature=0.35,
        model_override=tf_model,
    )
    if provider != "local_rule_fallback":
        await log_credit_usage(db, provider, "turns", 1, user_id=current_user.id)
        await db.commit()

    questions = fallback_qs
    allowed_ids = {"competitor": "competitors", "proof_usp": "key_usp", "risk_reversal": "risk_reversal", "top_objection": "common_misconceptions"}
    if provider != "local_rule_fallback":
        try:
            parsed = json.loads(raw)
            raw_list = parsed.get("questions") if isinstance(parsed, dict) else None
            if isinstance(raw_list, list):
                validated: list[dict] = []
                seen_ids: set[str] = set()
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    qid = _clean_text(str(item.get("id") or "")).lower()
                    qtext = _clean_text(str(item.get("question") or ""))
                    ph = _clean_text(str(item.get("placeholder") or ""))
                    if qid in allowed_ids and qid not in seen_ids and len(qtext) >= 12:
                        validated.append(
                            {
                                "id": qid,
                                "question": qtext[:240],
                                "placeholder": ph[:160] or "Enter your answer...",
                                "fact_key": allowed_ids[qid],
                            }
                        )
                        seen_ids.add(qid)
                if len(validated) >= 3:
                    questions = validated[:4]
        except Exception:
            questions = fallback_qs

    return {
        "questions": questions,
        "llm_provider": provider,
        "is_fallback": provider == "local_rule_fallback",
    }


@router.post("/onboarding/finalize")
async def finalize_hybrid_product_onboarding(
    body: ProductOnboardingFinalizeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Step 2 of Hybrid Product Onboarding: persists Product with cleanly separated verified_facts vs inferred_assumptions."""
    await enforce_custom_product_quota(db, current_user)
    user = current_user
    clean_name = _clean_text(body.name)
    clean_cat = _clean_text(body.category) or "Custom Product"
    clean_desc = _clean_text(body.short_description)
    clean_buyer = _clean_text(body.target_buyer_summary)

    answers_by_id = {
        _clean_text(a.id).lower(): _clean_text(a.answer)
        for a in body.answers
        if _clean_text(a.id)
    }

    verified_facts: dict = {
        "confirmed_qa": {
            _clean_text(a.id).lower(): _clean_text(a.answer)
            for a in body.answers
            if _clean_text(a.answer)
        }
    }
    inferred_assumptions: dict = {
        "generated_from": "hybrid_onboarding",
        "assumptions_notes": [],
    }

    # 1. Key USP / Proof
    usp_ans = answers_by_id.get("proof_usp", "")
    if usp_ans:
        verified_facts["key_usp"] = usp_ans
    else:
        inferred_assumptions["key_usp"] = clean_desc
        inferred_assumptions["assumptions_notes"].append(
            "Key USP/proof inferred from short description (not explicitly confirmed in Q&A)."
        )

    # 2. Risk Reversal / Refund / Trial
    risk_ans = answers_by_id.get("risk_reversal", "")
    if risk_ans:
        verified_facts["risk_reversal"] = risk_ans
    else:
        inferred_assumptions["risk_reversal"] = "Standard onboarding walkthrough and written scope before full commitment"
        inferred_assumptions["assumptions_notes"].append(
            "Refund/trial policy not confirmed; AI buyers will ask for written risk-reversal terms."
        )

    # 3. Competitor & Typical Price
    comp_ans = answers_by_id.get("competitor", "")
    default_comp_price = _default_comp_price(body.selling_price)
    if comp_ans:
        comp_name, parsed_price = _parse_competitor_from_answer(comp_ans, body.selling_price)
        if parsed_price is not None:
            verified_facts["competitors"] = [
                {
                    "name": comp_name,
                    "typical_price": parsed_price,
                    "tradeoff": "Lower upfront price with weaker personalized service/outcomes",
                }
            ]
        else:
            verified_facts["competitors"] = [
                {
                    "name": comp_name,
                    "typical_price": default_comp_price,
                    "tradeoff": "Lower upfront price with weaker personalized service/outcomes",
                }
            ]
            inferred_assumptions["assumed_competitor_price"] = default_comp_price
            inferred_assumptions["assumptions_notes"].append(
                f"Competitor '{comp_name}' confirmed, but typical price assumed at ₹{int(round(default_comp_price)):,} (~65% of list)."
            )
    else:
        inferred_assumptions["competitors"] = [
            {
                "name": "Cheaper Market Alternative",
                "typical_price": default_comp_price,
                "tradeoff": "Lower upfront price with weaker support/quality",
            }
        ]
        inferred_assumptions["assumptions_notes"].append(
            f"No competitor specified; AI assumed a cheaper market alternative around ₹{int(round(default_comp_price)):,}."
        )

    # 4. Top Objection / Misconceptions
    obj_ans = answers_by_id.get("top_objection", "")
    comp_label = (
        verified_facts["competitors"][0]["name"]
        if verified_facts.get("competitors")
        else inferred_assumptions["competitors"][0]["name"]
    )
    if obj_ans:
        verified_facts["common_misconceptions"] = [obj_ans]
        inferred_assumptions["common_misconceptions"] = [
            f"{clean_name} sounds overpriced compared to {comp_label}"
        ]
        inferred_assumptions["assumptions_notes"].append(
            f"Added secondary price-comparison skepticism against {comp_label} alongside your confirmed objection."
        )
    else:
        inferred_assumptions["common_misconceptions"] = [
            f"{clean_name} sounds overpriced compared to {comp_label}",
            "Post-sales support and real outcomes rarely match the sales pitch",
        ]
        inferred_assumptions["assumptions_notes"].append(
            "Top customer misconceptions were AI-inferred because no objection was entered."
        )

    # 5. Target Buyer Summary
    if not clean_buyer:
        clean_buyer = f"Indian {clean_cat} decision-maker evaluating {clean_name} for value vs cost"
        inferred_assumptions["target_buyer_summary"] = clean_buyer
        inferred_assumptions["assumptions_notes"].append("Target buyer summary inferred from product category and price.")

    product = Product(
        owner_user_id=user.id,
        name=clean_name,
        category=clean_cat,
        selling_price=body.selling_price,
        currency="INR",
        short_description=clean_desc,
        target_buyer_summary=clean_buyer,
        verified_facts_json=verified_facts,
        inferred_assumptions_json=inferred_assumptions,
        is_builtin_template=False,
    )
    db.add(product)
    await db.commit()
    await db.refresh(product)
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "selling_price": product.selling_price,
        "currency": product.currency,
        "short_description": product.short_description,
        "target_buyer_summary": product.target_buyer_summary,
        "verified_facts": product.verified_facts_json,
        "inferred_assumptions": product.inferred_assumptions_json,
        "is_builtin_template": False,
    }


@router.get("")
async def list_products(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    builtin_count = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(Product.is_builtin_template.is_(True))
            )
        ).scalar_one()
        or 0
    )
    if builtin_count < len(BUILTIN_PLAYBOOKS):
        await ensure_flagship_playbook_seeded(db)

    stmt = select(Product)
    if not is_admin_user(current_user):
        stmt = stmt.where(or_(Product.is_builtin_template.is_(True), Product.owner_user_id == current_user.id))
    stmt = stmt.order_by(Product.is_builtin_template.desc(), Product.created_at.desc())
    res = await db.execute(stmt)
    items = list(res.scalars().all())
    if not items:
        await ensure_flagship_playbook_seeded(db)
        res = await db.execute(stmt)
        items = list(res.scalars().all())

    builtin_order = {pb["name"]: idx for idx, pb in enumerate(BUILTIN_PLAYBOOKS)}

    def _sort_key(p: Product) -> tuple[int, int]:
        if p.is_builtin_template and p.name == FLAGSHIP_JEE_PLAYBOOK["name"]:
            return (0, 0)
        if p.is_builtin_template:
            if p.name in builtin_order:
                return (1, builtin_order[p.name])
            return (2, 0)
        return (3, 0)

    items = sorted(items, key=_sort_key)
    return [
        {
            "id": p.id,
            "name": p.name,
            "category": p.category,
            "selling_price": p.selling_price,
            "currency": p.currency,
            "short_description": p.short_description,
            "target_buyer_summary": p.target_buyer_summary,
            "verified_facts": p.verified_facts_json,
            "inferred_assumptions": p.inferred_assumptions_json,
            "is_builtin_template": p.is_builtin_template,
        }
        for p in items
    ]


@router.post("")
async def create_quick_custom_product(
    body: QuickCustomProductRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_custom_product_quota(db, current_user)
    user = current_user
    clean_name = _clean_text(body.name)
    clean_category = _clean_text(body.category) or "Custom Product"
    clean_desc = _clean_text(body.short_description)
    clean_buyer = _clean_text(body.target_buyer_summary)
    clean_usp = _clean_text(body.key_usp_or_proof)
    clean_comp = _clean_text(body.main_competitor_name) or "Cheaper Market Alternative"
    comp_price = body.main_competitor_price or _default_comp_price(body.selling_price)
    verified_facts = {
        "key_usp": clean_usp or clean_desc,
        "competitors": [
            {
                "name": clean_comp,
                "typical_price": comp_price,
                "tradeoff": "Lower upfront cost with weaker personalized service/quality",
            }
        ],
        "common_misconceptions": [
            f"{clean_name} sounds overpriced compared to {clean_comp}",
            "After-sales support and promised outcomes rarely match the sales pitch",
        ],
    }
    product = Product(
        owner_user_id=user.id,
        name=clean_name,
        category=clean_category,
        selling_price=body.selling_price,
        currency="INR",
        short_description=clean_desc,
        target_buyer_summary=clean_buyer,
        verified_facts_json=verified_facts,
        inferred_assumptions_json={"generated_from": "quick_custom_form"},
        is_builtin_template=False,
    )
    db.add(product)
    await db.commit()
    await db.refresh(product)
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "selling_price": product.selling_price,
        "currency": product.currency,
        "short_description": product.short_description,
        "target_buyer_summary": product.target_buyer_summary,
        "verified_facts": product.verified_facts_json,
        "inferred_assumptions": product.inferred_assumptions_json,
        "is_builtin_template": False,
    }
