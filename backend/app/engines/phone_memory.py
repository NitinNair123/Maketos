"""Compact public facts for a resumed call or its direct follow-up.

Rebuild from this call's committed turns. Only fixed categories and amounts
literally quoted by the seller can enter the instruction, never private state.
"""
import re

from app.engines.buyer_dialogue import replay
from app.engines.offer_parser import hindi_thousands, mentioned_amounts


_CLASS = re.compile(r"\b(?:class(?:es)?|batch(?:es)?|sessions?)\b|क्लास|कक्षा|बैच")
_WEEKEND = re.compile(r"\bweek[- ]?ends?\b|वीकेंड|वीकएंड|शनिवार.{0,12}रविवार")
_WEEKDAY = re.compile(r"\bweek[- ]?days?\b|वीकडे|सोमवार.{0,12}शुक्रवार")
_ONLY = re.compile(r"\b(?:only|sirf|bas)\b|सिर्फ|केवल")
_NEGATED = re.compile(r"\b(?:no|not|never|nahi|nahin|instead|except|if|unless|can|could|would)\b|नहीं|अगर|क्या")
_CLAUSE = re.compile(r"(?<=[।.?!？])\s+")
_FEE = re.compile(r"₹|\b(?:rs|inr|rupees?|fees?|costs?|price)\b|फ[ीि]स|फ़ीस|रुप[येए]|कीमत")
_TOPICS = frozenset(("support", "refund", "warranty", "fees", "schedule", "evidence"))
_DAYS = {"weekends": "weekends", "weekdays": "weekdays"}


def public_facts(rows, *, followup=False) -> dict:
    facts = {}
    history = []
    for row in rows:
        seller = row.speaker == "trainee"
        if followup:
            history.append({"role": "user" if seller else "assistant", "content": row.transcript})
        if not seller:
            continue
        amount = row.detected_price_offer
        for part in _CLAUSE.split(row.transcript.casefold()):
            if _CLASS.search(part):
                weekend, weekday = bool(_WEEKEND.search(part)), bool(_WEEKDAY.search(part))
                if weekend or weekday:
                    if not part.endswith(("?", "？")):
                        # A contradiction supersedes an old rule even if the new
                        # arrangement is unclear. Never infer a callback time.
                        facts.pop("classes", None)
                        if weekend != weekday and _ONLY.search(part) and not _NEGATED.search(part):
                            facts["classes"] = "weekends" if weekend else "weekdays"
            if amount and _FEE.search(part) and not part.endswith(("?", "？")):
                # A parsed discount can be calculated from a private list price.
                # Carry only explicit rupee amounts from this same utterance.
                facts.pop("quote", None)
                facts.pop("period", None)
                if (0 < amount < 1_000_000_000 and amount == int(amount)
                        and not _NEGATED.search(part)
                        and any(value == amount for _, _, value in mentioned_amounts(part))):
                    facts["quote"] = int(amount)
                    if re.search(r"\b(?:annual|yearly|full year|per year)\b|साल|वार्षिक", part):
                        facts["period"] = "annual"
    if followup:
        exchange = replay(history, "")
        if exchange.promised:
            facts["promised"] = exchange.promised
        if exchange.pending:
            facts["open"] = exchange.pending[-1]
        if exchange.settled:
            facts["answered"] = exchange.settled[-1]
    return facts


def recall(facts, *, prior=False, language="") -> str:
    if not isinstance(facts, dict):
        return ""
    details = []
    days = facts.get("classes")
    if isinstance(days, str) and days in _DAYS:
        details.append(f"classes on {_DAYS[days]} only")
    price = facts.get("quote")
    if type(price) is int and 0 < price < 1_000_000_000:
        period = "annual " if facts.get("period") == "annual" else ""
        spoken = hindi_thousands(price) if language in ("hindi", "hinglish") else ""
        wording = f" (say {spoken})" if spoken else ""
        details.append(f"latest quoted {period}fee ₹{price:,}{wording}. Use this instead of older quotes. No agreement implied")
    for key, cue in (("promised", "promised, receipt unconfirmed"), ("open", "still open"),
                     ("answered", "already answered")):
        topic = facts.get(key)
        if isinstance(topic, str) and topic in _TOPICS:
            details.append(f"{cue}: {topic}")
    if not details:
        return ""
    when = "Last call" if prior else "Earlier this call"
    return f"\n{when}, based on what was said (unverified): " + "; ".join(details) + "."
