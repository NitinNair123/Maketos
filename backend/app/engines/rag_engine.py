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
    (
        "refund_days",
        re.compile(
            r"(\d{1,3})[\s-]*(?:day|days|din)\s+(?:(?:full|no[\s-]*questions[\s-]*asked|100%|fee|written|easy)\s+){0,4}"
            r"(?:refund|money[\s-]*back|return)",
            re.I,
        ),
    ),
    (
        "trial_days",
        re.compile(
            r"(\d{1,3})[\s-]*(?:day|days|din)\s+(?:(?:free|paid|risk[\s-]*free|live|guided)\s+){0,3}"
            r"(?:trial|pilot|demo)",
            re.I,
        ),
    ),
    ("batch_size", re.compile(r"(\d{1,4})\s+(?:students?|seats?|learners?)(?:\s+per\s+batch|\s+max|\s+cap)?", re.I)),
    ("percent", re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)),
    ("duration_months", re.compile(r"(\d{1,3})[\s-]*(?:month|months|mahine)\b", re.I)),
    ("response_hours", re.compile(r"(\d{1,3})[\s-]*(?:hour|hours|hr|hrs|ghante)\b", re.I)),
    (
        "rupee_amount",
        re.compile(
            r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)(?:\s*(k|hazaar|hajar|hazar|thousand|lakh|lac|lakhs|lacs))?\b",
            re.I,
        ),
    ),
]

_STANDALONE_RUPEE_MULTIPLIER_RE = re.compile(
    r"\b(\d{1,4}(?:\.\d+)?)\s*(k|hazaar|hajar|hazar|thousand|lakh|lac|lakhs|lacs)\b",
    re.I,
)

_WORD_NUMBERS: dict[str, float] = {
    "zero": 0, "one": 1, "ek": 1, "two": 2, "do": 2, "three": 3, "teen": 3,
    "four": 4, "chaar": 4, "char": 4, "five": 5, "paanch": 5, "panch": 5,
    "six": 6, "chhah": 6, "chhe": 6, "che": 6, "seven": 7, "saat": 7, "sat": 7,
    "eight": 8, "aath": 8, "ath": 8, "nine": 9, "nau": 9,
    "ten": 10, "das": 10, "eleven": 11, "gyarah": 11, "twelve": 12, "barah": 12,
    "thirteen": 13, "terah": 13, "fourteen": 14, "chaudah": 14,
    "fifteen": 15, "pandrah": 15, "sixteen": 16, "solah": 16,
    "seventeen": 17, "satrah": 17, "eighteen": 18, "atharah": 18,
    "nineteen": 19, "unnees": 19, "twenty": 20, "bees": 20,
    "ikkees": 21, "baees": 22, "pachchees": 25, "pachis": 25, "pacchees": 25, "pachees": 25,
    "thirty": 30, "tees": 30, "paintees": 35, "chhattees": 36,
    "forty": 40, "chalis": 40, "paitalis": 45,
    "fifty": 50, "pachaas": 50, "pachas": 50, "pachpan": 55,
    "sixty": 60, "saath": 60, "seventy": 70, "sattar": 70, "pichhattar": 75,
    "eighty": 80, "assi": 80, "ninety": 90, "nabbe": 90,
    "hundred": 100, "sau": 100,
    "dedh": 1.5, "dhai": 2.5,
}
_WORD_MULTIPLIERS: dict[str, float] = {
    "k": 1_000.0,
    "thousand": 1_000.0,
    "hazaar": 1_000.0,
    "hajar": 1_000.0,
    "hazar": 1_000.0,
    "lakh": 100_000.0,
    "lac": 100_000.0,
    "lakhs": 100_000.0,
    "lacs": 100_000.0,
}
_WORD_NUM_SEQUENCE_RE = re.compile(
    r"\b((?:(?:saade|sade)\s+)?(?:"
    + "|".join(re.escape(w) for w in _WORD_NUMBERS)
    + r")(?:[\s-]+(?:"
    + "|".join(re.escape(w) for w in (*_WORD_NUMBERS, *_WORD_MULTIPLIERS))
    + r")){0,4}\s+(?:"
    + "|".join(re.escape(m) for m in _WORD_MULTIPLIERS)
    + r"))\b",
    re.I,
)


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


def _scale_rupee_value(num: float, unit: str) -> str:
    u = (unit or "").lower()
    if u in ("lakh", "lac", "lakhs", "lacs"):
        num *= 100_000.0
    elif u in ("k", "hazaar", "hajar", "hazar", "thousand"):
        num *= 1_000.0
    return str(int(round(num)))


def _extract_word_rupee_amounts(text: str) -> set[str]:
    vals: set[str] = set()
    for m in _WORD_NUM_SEQUENCE_RE.finditer(text or ""):
        tokens = [t.lower() for t in re.split(r"[\s-]+", m.group(1).strip()) if t]
        total = 0.0
        current = 0.0
        half_pending = False
        matched_mult = False
        for tok in tokens:
            if tok in ("saade", "sade"):
                half_pending = True
                continue
            if tok in _WORD_MULTIPLIERS:
                base = current if current > 0 else 1.0
                if half_pending:
                    base += 0.5
                    half_pending = False
                total += base * _WORD_MULTIPLIERS[tok]
                current = 0.0
                matched_mult = True
            elif tok in _WORD_NUMBERS:
                val = _WORD_NUMBERS[tok]
                if val == 100 and current > 0:
                    current *= 100.0
                else:
                    current += val
        if matched_mult and total > 0:
            vals.add(str(int(round(total))))
    return vals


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
                    vals.add(_scale_rupee_value(num, unit))
                except Exception:
                    continue
            else:
                vals.add(raw)
        if vals:
            found[key] = vals

    # Standalone numeric + k/hazaar/thousand/lakh (without ₹/Rs prefix)
    rupee_vals = found.setdefault("rupee_amount", set())
    for m in _STANDALONE_RUPEE_MULTIPLIER_RE.finditer(text or ""):
        try:
            rupee_vals.add(_scale_rupee_value(float(m.group(1)), m.group(2)))
        except Exception:
            continue
    # English & Hinglish word numbers (e.g. "fifteen thousand", "pachchees hazaar", "dedh lakh")
    rupee_vals.update(_extract_word_rupee_amounts(text or ""))
    if not rupee_vals:
        found.pop("rupee_amount", None)
    return found


def _make_excerpt(text: str, max_len: int = 180) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def _find_source_chunk(chunks: list[dict], chunk_metrics: list[dict[str, set[str]]], metric_key: str, target_val: str) -> dict:
    for chunk, metrics in zip(chunks, chunk_metrics):
        if target_val in metrics.get(metric_key, set()):
            return chunk
    return chunks[0]


def verify_vocal_claim_against_docs(rep_transcript: str, chunks: list[dict]) -> dict:
    """Cross-check numbers & policy claims spoken by the trainee against retrieved document chunks."""
    if not chunks:
        return {"status": None, "summary": "", "matched_chunks": [], "citations": []}

    combined_doc = "\n".join(c["text"] for c in chunks)
    spoken_metrics = _extract_metrics(rep_transcript)
    doc_metrics = _extract_metrics(combined_doc)
    chunk_metrics = [_extract_metrics(str(c.get("text") or "")) for c in chunks]

    confirmed_items: list[str] = []
    mismatched_items: list[str] = []
    citations: list[dict] = []

    for metric_key, spoken_vals in spoken_metrics.items():
        doc_vals = doc_metrics.get(metric_key)
        if not doc_vals:
            continue
        label = metric_key.replace("_", " ")
        if spoken_vals & doc_vals:
            matched_val = sorted(spoken_vals & doc_vals)[0]
            confirmed_items.append(f"{label}={matched_val}")
            src = _find_source_chunk(chunks, chunk_metrics, metric_key, matched_val)
            citations.append(
                {
                    "kind": "confirmed",
                    "metric": metric_key,
                    "spoken_value": matched_val,
                    "doc_value": matched_val,
                    "filename": str(src.get("filename") or "document"),
                    "chunk_idx": int(src.get("chunk_idx", 0)),
                    "excerpt": _make_excerpt(str(src.get("text") or ""), 180),
                }
            )
        else:
            sv = sorted(spoken_vals)[0]
            dv = sorted(doc_vals)[0]
            mismatched_items.append(f"spoke {label}={sv}, but document states {dv}")
            src = _find_source_chunk(chunks, chunk_metrics, metric_key, dv)
            citations.append(
                {
                    "kind": "mismatch",
                    "metric": metric_key,
                    "spoken_value": sv,
                    "doc_value": dv,
                    "filename": str(src.get("filename") or "document"),
                    "chunk_idx": int(src.get("chunk_idx", 0)),
                    "excerpt": _make_excerpt(str(src.get("text") or ""), 180),
                }
            )

    if mismatched_items:
        return {
            "status": "mismatch",
            "summary": "; ".join(mismatched_items),
            "matched_chunks": chunks,
            "citations": citations,
        }
    if confirmed_items:
        return {
            "status": "confirmed",
            "summary": ", ".join(confirmed_items),
            "matched_chunks": chunks,
            "citations": citations,
        }
    return {
        "status": "referenced",
        "summary": "Document is shared on this call; check whether the salesperson's claim is backed by it.",
        "matched_chunks": chunks,
        "citations": [],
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
