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



_STOP = re.compile(r"\b(?:don['’]?t|dont|do not|not|no|never|stop|cancel|avoid|mat|nahi|without|except|hold off)\b|(?<!\S)मत(?:\s|$)|नहीं|வேண்டாம்|వద్దు|വേണ്ട|না |નહીં|ಬೇಡ|नको|ਨਾ |ନାହିଁ", re.I)
_SHARE = re.compile(r"\b(?:share|send|bhej\w*|forward)\b|भेज|शेयर|அனுப்பு|పంప|അയക്ക|পাঠা|મોકલ|ಕಳುಹಿ|पाठव|ਭੇਜ|ପଠା", re.I)
_TOPICS = {
    "pricing": r"\b(?:pricing|prices?|fees?|cost|emi|keemat|rates?)\b|कीमत|फीस|விலை|ధర|വില|দাম|કિંમત|ಬೆಲೆ|किंमत|ਕੀਮਤ|ଦାମ",
    "brochure": r"\bbrochure\b",
    "results": r"\b(?:results?|case stud(?:y|ies)|percentile|dropper)\b",
    "comparison": r"\b(?:compare|comparison|tally|versus|vs)\b",
    "compliance": r"\b(?:compliance|rbi|security|pci)\b",
    "warranty": r"\bwarranty\b",
    "settlement": r"\bsettlements?\b",
    "refund": r"\b(?:refunds?|return policy|exit policy)\b",
    "sla": r"\bsla\b",
}


def command_kind(text: str) -> str:
    """Only affirmative, explicit sharing requests can mutate the simulated call."""
    if _STOP.search(text) or re.search(r"\b(?:isn|wouldn|shouldn|can|won|didn)[’']t\b|\b(?:cannot|refrain|hold back)\b", text, re.I):
        return "blocked"
    if re.search(r"\b(?:schedule|calendar|invite|book|reschedule|callback|demo tomorrow|call tomorrow)\b", text, re.I):
        return "calendar"
    if re.search(r"\b(?:e-?mail|whatsapp|sms|draft|compose|write)\b", text, re.I):
        return "draft"
    if re.search(r"\b(?:find|show|preview|look up|what|which|summari[sz]e|recap|remind)\b", text, re.I):
        return "lookup"
    if _SHARE.search(text) and not re.search(r"\b(?:if|unless|maybe|should|might|or|later|tomorrow|when|already|why|how|did|whether)\b", text, re.I):
        return "share"
    return "unknown"


def match_vault_docs(query: str, product_name: str = "", top_k: int = 1) -> list[dict]:
    """Require explicit topic evidence and resolve every requested topic or none."""
    text = strip_cowork_wake_phrase(query).casefold()
    if command_kind(text) in ("blocked", "calendar") or re.search(r"\b(?:or|instead|unless|if)\b", text):
        return []
    products = ("shieldpay", "rankboost", "flowsync")
    active = next((p for p in products if p in product_name.casefold()), None)
    named = [p for p in products if p in text]
    if len(named) > 1 or (named and active and active != named[0]):
        return []
    if not active and product_name and named:
        return []
    active = active or (named[0] if named else None)
    topics = [k for k, pattern in _TOPICS.items() if re.search(pattern, text)]
    docs = list_shared_vault_docs()
    selected = {}
    for topic in topics:
        candidates = [d for d in docs if topic in d["filename"] and
                      (d["category"] == "General Policy" or (active and active in d["filename"]))]
        if topic == "sla" and len(candidates) > 1:
            candidates = [d for d in candidates if (d["category"] == "General Policy") == ("refund" in topics)]
        if len(candidates) != 1:
            return []
        doc = candidates[0]
        selected[doc["filename"]] = doc
    if len(selected) > top_k:
        return []
    return [{**doc, "text": read_vault_doc_text(name)[1], "score": 100.0}
            for name, doc in selected.items()]
