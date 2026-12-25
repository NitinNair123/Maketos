"""In-Call RAG Engine: Document Chunking, Fast Retrieval & Vocal Claim Verification.

Allows trainees to upload brochures, pricing sheets, or SLA PDFs mid-call, share info vocally,
and lets the AI buyer confirm accurate spoken facts or challenge contradictions against the document.
"""

from __future__ import annotations

import re

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "will", "would",
    "have", "has", "had", "not", "but", "our", "your", "you", "can", "all", "any", "one", "get",
    "got", "per", "also", "very", "just", "about", "what", "when", "where", "which", "how", "who",
    "hai", "hain", "aur", "nahi", "kya", "aap", "hum", "mein", "liye", "se", "ke", "ka", "ki", "ko",
}

_TOKEN_RE = re.compile(r"[a-z0-9\u0900-\u0d7f]{2,}", re.I)
_INJECTION_STRIP_RE = re.compile(
    r"={3,}|<\/?(?:shared_document|system|instructions?|salesperson_speech|customer_reply|call_transcript)[^>]*>",
    re.I,
)

# Metric extractors for cross-checking spoken claims vs. document text
_METRIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("refund_days", re.compile(r"(\d{1,3})[\s-]*day(?:s)?\s+(?:full\s+|no[\s-]questions[\s-]+)?(?:refund|money[\s-]*back|return)", re.I)),
    ("trial_days", re.compile(r"(\d{1,3})[\s-]*day(?:s)?\s+(?:free\s+)?(?:trial|pilot|demo)", re.I)),
    ("batch_size", re.compile(r"(\d{1,4})\s+(?:students?|seats?|learners?)(?:\s+per\s+batch|\s+max|\s+cap)?", re.I)),
    ("percent", re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%", re.I)),
    ("rupee_amount", re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]{2,9})(?:\s*(k|lakh|lac))?", re.I)),
]


def sanitize_doc_text(text: str) -> str:
    cleaned = _INJECTION_STRIP_RE.sub(" ", text or "")
    cleaned = re.sub(r"[\r\t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"[ ]{2,}", " ", cleaned)
    return cleaned.strip()


def chunk_document_text(text: str, chunk_size: int = 450, overlap: int = 80) -> list[dict]:
    """Split sanitized document text into overlapping chunks for retrieval."""
    clean = sanitize_doc_text(text)
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [{"idx": 0, "text": clean}]

    chunks: list[dict] = []
    start = 0
    idx = 0
    n = len(clean)
    while start < n and idx < 60:
        end = min(n, start + chunk_size)
        if end < n:
            # Prefer snapping to a nearby sentence/line boundary
            snap = max(clean.rfind("\n", start, end), clean.rfind(". ", start, end))
            if snap > start + chunk_size // 2:
                end = snap + 1
        piece = clean[start:end].strip()
        if piece:
            chunks.append({"idx": idx, "text": piece})
            idx += 1
        if end >= n:
            break
        start = max(start + 1, end - overlap)
    return chunks


def _tokenize(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS}


def retrieve_relevant_chunks(docs: list[dict], query_text: str, top_k: int = 3) -> list[dict]:
    """Fast (<2ms) token + Indian-script + numeric weighted retriever over session documents."""
    if not docs:
        return []
    q_tokens = _tokenize(query_text)
    q_nums = set(re.findall(r"\d[\d,]*", query_text or ""))
    scored: list[tuple[float, dict]] = []

    for doc in docs:
        fname = str(doc.get("filename") or "document")
        for ch in doc.get("chunks") or []:
            if not isinstance(ch, dict):
                continue
            ctext = str(ch.get("text") or "").strip()
            if not ctext:
                continue
            c_tokens = _tokenize(ctext)
            overlap = len(q_tokens & c_tokens) if q_tokens else 0
            c_nums = set(re.findall(r"\d[\d,]*", ctext))
            num_overlap = len(q_nums & c_nums) if q_nums else 0
            score = overlap * 1.5 + num_overlap * 2.5
            # If query has no lexical overlap, still keep chunk 0 lightly ranked so shared doc is visible
            if score == 0.0 and int(ch.get("idx", 0)) == 0:
                score = 0.25
            if score > 0:
                scored.append(
                    (
                        score,
                        {
                            "filename": fname,
                            "chunk_idx": int(ch.get("idx", 0)),
                            "text": ctext[:500],
                            "score": round(score, 2),
                        },
                    )
                )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:top_k]]


def _extract_metrics(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for key, pat in _METRIC_PATTERNS:
        vals: set[str] = set()
        for m in pat.finditer(text or ""):
            raw = m.group(1).replace(",", "")
            if key == "rupee_amount":
                try:
                    num = float(raw)
                    unit = (m.group(2) or "").lower()
                    if unit in ("lakh", "lac"):
                        num *= 100_000.0
                    elif unit == "k":
                        num *= 1_000.0
                    vals.add(str(int(round(num))))
                except Exception:
                    continue
            else:
                vals.add(raw)
        if vals:
            found[key] = vals
    return found


def verify_vocal_claim_against_docs(rep_transcript: str, chunks: list[dict]) -> dict:
    """Cross-check numbers & policy claims spoken by the trainee against retrieved document chunks."""
    if not chunks:
        return {"status": None, "summary": "", "matched_chunks": []}

    combined_doc = "\n".join(c["text"] for c in chunks)
    spoken_metrics = _extract_metrics(rep_transcript)
    doc_metrics = _extract_metrics(combined_doc)

    confirmed_items: list[str] = []
    mismatched_items: list[str] = []

    for metric_key, spoken_vals in spoken_metrics.items():
        doc_vals = doc_metrics.get(metric_key)
        if not doc_vals:
            continue
        if spoken_vals & doc_vals:
            label = metric_key.replace("_", " ")
            matched_val = sorted(spoken_vals & doc_vals)[0]
            confirmed_items.append(f"{label}={matched_val}")
        else:
            label = metric_key.replace("_", " ")
            sv = sorted(spoken_vals)[0]
            dv = sorted(doc_vals)[0]
            mismatched_items.append(f"spoke {label}={sv}, but document states {dv}")

    if mismatched_items:
        return {
            "status": "mismatch",
            "summary": "; ".join(mismatched_items),
            "matched_chunks": chunks,
        }
    if confirmed_items:
        return {
            "status": "confirmed",
            "summary": ", ".join(confirmed_items),
            "matched_chunks": chunks,
        }
    return {
        "status": "referenced",
        "summary": "Document is shared on this call; check whether the salesperson's claim is backed by it.",
        "matched_chunks": chunks,
    }


def format_rag_context_for_prompt(verification: dict) -> str:
    """Format retrieved chunks safely inside untrusted <shared_document> tags."""
    chunks = verification.get("matched_chunks") or []
    if not chunks:
        return "No documents shared on this call yet."

    status = verification.get("status")
    summary = str(verification.get("summary") or "")
    doc_blocks = [
        f'<shared_document source="{c["filename"]}" chunk="{c["chunk_idx"]}">\n{c["text"]}\n</shared_document>'
        for c in chunks
    ]
    joined = "\n".join(doc_blocks)

    if status == "mismatch":
        directive = (
            f"VERIFICATION ALERT (CONTRADICTION): The salesperson {summary}. "
            "Politely call out the mismatch like a sharp real buyer looking at the PDF they sent "
            "(do NOT invent rules or accept the wrong number)."
        )
    elif status == "confirmed":
        directive = (
            f"VERIFICATION NOTE (MATCH): The salesperson's spoken details match the document ({summary}). "
            "Briefly acknowledge seeing it in the shared document if relevant, while keeping your normal persona skepticism."
        )
    else:
        directive = (
            "The salesperson shared this document with you. Only confirm facts actually written inside <shared_document>; "
            "ask them to clarify anything missing."
        )

    return f"{directive}\n{joined}"
