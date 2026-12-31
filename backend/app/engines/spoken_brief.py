"""Translate generated lead-card fields into private cues before voice generation.

Only match our own templates, including those already saved in customer records.
Leave documents, previous claims, seller messages and custom requirements intact.
"""
import re

ENQUIRY_PREFIX = "Inquired about "
ENQUIRY_SUFFIX = " pricing and outcome track record."
SUPPORT_CONCERN = " won't deliver personalized support after payment is made"
STUDY_CONCERN = "Offline coaching wastes 2 hours daily in traffic, yet I worry online batches lack personal accountability."

_NAME_REQUEST = re.compile(
    r"\b(?:which|what|kaun ?sa|konsa|kis)\s+(?:exact\s+)?(?:product|batch|plan|course|model|brand|package)\b"
    r"|\b(?:product|batch|plan|course|model|brand|package)\s+(?:ka\s+)?(?:name|naam)\b"
    r"|\b(?:spell|full name of|poora naam|pura naam)\b"
    r"|(?:कौन सा|कौनसा|किस)\s*(?:कोर्स|बैच|प्लान|प्रोडक्ट|ब्रांड|मॉडल|course|batch|plan|product)"
    r"|(?:कोर्स|बैच|प्लान|प्रोडक्ट|ब्रांड|मॉडल|course|batch|plan|product)\s*का\s*नाम|पूरा नाम",
    re.I,
)

# Keep the subject of the enquiry, including when a seller skips introductions.
_TOPICS = (
    (r"\bJEE\b", "JEE prep"),
    (r"\bCRM\b", "the CRM"),
    (r"\bPOS\b", "the POS machine"),
    (r"\b(insurance|policy)\b", "the policy"),
    (r"\b(batch|course|classes)\b", "the classes"),
)


def enquiry_cue(requirement: str, *, caller: str = "", live: bool = False) -> str:
    if not (requirement.startswith(ENQUIRY_PREFIX) and requirement.endswith(ENQUIRY_SUFFIX)):
        return requirement
    title = requirement[len(ENQUIRY_PREFIX):-len(ENQUIRY_SUFFIX)].strip()
    if _NAME_REQUEST.search(caller):
        return f"You wanted costs and results. Identify it briefly if needed: {title}"
    short = re.split(r"\s+[—–|]\s+", title, maxsplit=1)[0]
    topic = next((label for pattern, label in _TOPICS if re.search(pattern, title, re.I)), None)
    if not topic:
        topic = short if len(short.split()) <= 4 else "the offer"
    cue = f"You asked about {topic}. You care what it costs and whether it actually helps."
    # Live receives one instruction at connection time. Retain a short identifier
    # for a later direct question without feeding the whole catalogue heading.
    if live and topic != short and len(short.split()) <= 4:
        cue += f" Only if asked which brand: {short}."
    return cue


# These are sales-training hypotheses. Literal milestones/absolute claims
# from the scoring rubric must not become the buyer's personal history.
_PRIVATE_WORRIES = {
    STUDY_CONCERN: (
        "Two hours lost in traffic every day. If we switch to online classes, "
        "who'll notice if my child skips studying?"
    ),
    "Online JEE batches are just recorded videos where nobody solves doubts":
        "There might only be recordings and nobody to explain a tricky question.",
    "Without offline classroom pressure, students stop studying after 3 weeks":
        "It might be hard to keep up the routine at home once the novelty wears off.",
    "Only ₹1.5 Lakh Kota institutes produce under-5,000 ranks":
        "I wonder if a good rank is possible without spending a lot in Kota.",
    "Cheaper alternatives offer the exact same core value without paying a premium":
        "I might get the same thing for less.",
}


def concern_cue(text: str) -> str:
    if text.endswith(SUPPORT_CONCERN):
        return "Once I've paid, will anyone still take my calls if I get stuck?"
    return _PRIVATE_WORRIES.get(text, text)
