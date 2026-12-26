"""Shared Cowork Document Vault — safe lookup, wake-phrase stripping, and query matching."""

from __future__ import annotations

from pathlib import Path
import re

SHARED_DOCS_DIR = Path(__file__).resolve().parents[2] / "shared_docs"
_ALLOWED_SUFFIXES = {".txt", ".md"}

_WAKE_PREFIX_RE = re.compile(
    r"^\s*(?:hey|hi|ok(?:ay)?|yo|please|hello|excuse me)?[,.\s]*\bco[\s-]?work(?:er)?\b[,:\s.-]*",
    re.I,
)
_WAKE_DETECT_RE = re.compile(
    r"^\s*(?:hey|hi|ok(?:ay)?|yo|hello|excuse me)?[,\s]*co[\s-]?work(?:er)?\b",
    re.I,
)
_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "please", "share", "send", "give", "email",
    "mail", "whatsapp", "docs", "doc", "document", "documents", "file", "files", "client",
    "customer", "prospect", "call", "about", "our", "their", "them", "him", "her", "to", "me",
    "on", "in", "of", "a", "an", "can", "you", "will", "just", "right", "now", "wala", "bhej",
    "bhejo", "do", "ko", "ke", "ka", "ki", "ek", "ye", "yeh",
}
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "price": ("pricing", "cost", "fee", "fees", "emi", "bundle", "rate", "annual"),
    "pricing": ("price", "cost", "fee", "fees", "emi", "bundle", "annual"),
    "brochure": ("pricing", "overview", "plan", "features"),
    "refund": ("guarantee", "exit", "policy", "cancel", "clause"),
    "sla": ("uptime", "onboarding", "support", "warranty", "guarantee"),
    "result": ("results", "percentile", "case", "study", "studies", "outcome", "dropper"),
    "results": ("result", "percentile", "case", "study", "studies", "outcome"),
    "case": ("study", "studies", "results", "dropper"),
    "compare": ("comparison", "vs", "tally", "excel", "spreadsheet", "roi"),
    "comparison": ("compare", "vs", "tally", "excel", "spreadsheet", "roi"),
    "tally": ("comparison", "vs", "excel", "spreadsheet", "flowsync"),
    "compliance": ("rbi", "pci", "security", "warranty"),
    "rbi": ("compliance", "pci", "security", "settlement"),
    "warranty": ("swap", "hardware", "support", "compliance"),
    "settlement": ("instant", "weekend", "mdr", "shieldpay", "pos"),
    "policy": ("refund", "sla", "exit", "written", "guarantee"),
}


def _safe_resolve_doc(filename: str) -> Path:
    raw = (filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or ".." in raw:
        raise ValueError("Invalid vault document filename")
    root = SHARED_DOCS_DIR.resolve()
    target = (root / raw).resolve()
    if target.parent != root or target.suffix.lower() not in _ALLOWED_SUFFIXES:
        raise ValueError("Vault document outside shared directory")
    if not target.is_file():
        raise FileNotFoundError(f"Vault document not found: {raw}")
    return target


def _infer_title_and_category(filename: str, text: str) -> tuple[str, str]:
    first_line = ""
    for line in (text or "").splitlines():
        clean = line.strip().lstrip("#").strip()
        if clean:
            first_line = clean[:120]
            break
    title = first_line or filename.replace("_", " ").rsplit(".", 1)[0].title()
    lower = filename.lower()
    if "rankboost" in lower:
        category = "RankBoost Live"
    elif "flowsync" in lower:
        category = "FlowSync Ops CRM"
    elif "shieldpay" in lower:
        category = "ShieldPay Smart POS"
    else:
        category = "General Policy"
    return title, category


def list_shared_vault_docs() -> list[dict]:
    """List all documents stored inside backend/shared_docs/."""
    if not SHARED_DOCS_DIR.is_dir():
        return []
    docs: list[dict] = []
    for path in sorted(SHARED_DOCS_DIR.iterdir()):
        if not path.is_file() or path.suffix.lower() not in _ALLOWED_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        title, category = _infer_title_and_category(path.name, text)
        preview = re.sub(r"\s+", " ", text.replace("#", " ")).strip()[:180]
        docs.append(
            {
                "filename": path.name,
                "title": title,
                "category": category,
                "size_bytes": path.stat().st_size,
                "preview": preview,
            }
        )
    return docs


def read_vault_doc_text(filename: str) -> tuple[str, str]:
    """Safely read a document from the shared vault directory."""
    path = _safe_resolve_doc(filename)
    return path.name, path.read_text(encoding="utf-8", errors="replace")


def is_cowork_wake_command(text: str) -> bool:
    """Return True when an utterance starts with a Cowork wake phrase like 'Hey Cowork, ...'."""
    return bool(_WAKE_DETECT_RE.match(text or ""))


def strip_cowork_wake_phrase(text: str) -> str:
    """Strip leading 'Hey Cowork' / 'Ok Cowork' wake words from a voice command."""
    cleaned = (text or "").strip()
    while True:
        updated = _WAKE_PREFIX_RE.sub("", cleaned, count=1).strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned or (text or "").strip()


def _tokenize(text: str) -> set[str]:
    raw_tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {t for t in raw_tokens if len(t) >= 2 and t not in _STOPWORDS}


def match_vault_docs(query: str, product_name: str = "", top_k: int = 1) -> list[dict]:
    """Match a natural-language voice request to the best document(s) in backend/shared_docs/."""
    available = list_shared_vault_docs()
    if not available:
        return []

    clean_query = strip_cowork_wake_phrase(query)
    q_tokens = _tokenize(clean_query)
    expanded_q = set(q_tokens)
    for tok in list(q_tokens):
        expanded_q.update(_SYNONYMS.get(tok, ()))

    prod_tokens = _tokenize(product_name)
    scored: list[tuple[float, dict, str]] = []
    for meta in available:
        _, text = read_vault_doc_text(meta["filename"])
        name_tokens = _tokenize(meta["filename"].replace("_", " "))
        title_tokens = _tokenize(meta["title"])
        body_tokens = _tokenize(text)

        score = 0.0
        for tok in expanded_q:
            weight = 1.0 if tok in q_tokens else 0.55
            if tok in name_tokens:
                score += 4.5 * weight
            if tok in title_tokens:
                score += 3.0 * weight
            if tok in body_tokens:
                score += 1.0 * weight

        # Boost documents belonging to the active call's product when query is ambiguous/generic
        if prod_tokens and (prod_tokens & (name_tokens | title_tokens)):
            score += 2.2
        elif meta["category"] == "General Policy" and ({"refund", "policy", "sla", "exit", "written"} & expanded_q):
            score += 2.0

        scored.append((score, meta, text))

    scored.sort(key=lambda item: (item[0], item[1]["filename"]), reverse=True)
    results: list[dict] = []
    for score, meta, text in scored[: max(1, top_k)]:
        results.append(
            {
                "filename": meta["filename"],
                "title": meta["title"],
                "category": meta["category"],
                "size_bytes": meta["size_bytes"],
                "preview": meta["preview"],
                "text": text,
                "score": round(score, 2),
            }
        )
    return results
