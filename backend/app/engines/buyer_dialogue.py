"""Public dialogue evidence, replayable on reconnect and rewind.

Only fixed labels and directives leave this module. A topic mention alone is
not proof, and these decisions never grant permission to buy or disclose.
"""
import re
from dataclasses import dataclass

from app.engines.offer_parser import SyncTurnSignals

_TOPICS = {
    "refund": r"\b(?:refunds?|money back|cancellation)\b|रिफंड|रिफ़ंड|पैसे वापस|பணம் திரும்ப",
    "warranty": r"\b(?:warranty|replacement|repair)\b|वारंटी",
    "fees": r"\b(?:price|pricing|fees?|cost|charges?|how much|kitna|daam|keemat)\b|कीमत|फ़ीस|फीस|कितना|விலை|ధర|വില|দাম|કિંમત|ಬೆಲೆ|किंमत|ਕੀਮਤ|ଦାମ",
    "schedule": r"\b(?:timings?|schedule|what time|which days?|weekdays?|weekends?)\b|कितने बजे",
    "evidence": r"\b(?:proof|evidence|results|case stud(?:y|ies)|references?)\b|सबूत",
}
_QUESTION = re.compile(r"[?？]|कितन[ेीा]|क्या|कब|कैसे|कौन|कहाँ|\b(?:tell me|what|when|how|which|why|please explain|show me|kitna)\b")
_PRESSURE = re.compile(r"\b(?:buy now|sign up|pay now|last chance|limited time|enroll now|trust me|best in|guaranteed success|act now|only today)\b")
_PERMISSION = re.compile(r"\b(?:good time|bad time|can (?:i|we) (?:take|have|talk|speak|explain)|do you have (?:a |one |\d+ )?(?:minute|second|moment)|got a (?:minute|moment)|free to talk|baat kar sakte|time hai)\b|बात कर सकते")
_ACK = re.compile(r"(?:ok(?:ay)?|right|sure|yes|no|go on|i see|got it|h+m+|uh huh|haan|ji|accha|ठीक है|हाँ|சரி)[.! ,…]*")
_REPAIR = re.compile(r"\b(?:i meant|sorry i meant|my mistake|let me correct|correction|i misspoke|sorry that was|i got that wrong)\b")
_RECOGNITION = re.compile(r"\b(?:calling from|i am .{1,30} from|i'm .{1,30} from|this is .{1,30} from|speaking from|here from)\b")
_DETAIL = {
    "fees": (
        r"(?:₹|rs\.?|inr)\s*\d|\d[\d,]*\s*(?:rupees|k\b|per month|a month|रुपये|रुपए)"
        r"|\b(?:free of charge|no charge|no extra fee)\b"
        r"|(?:\d+|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|"
        r"thirty|forty|fifty|hundred|ek|do|teen|paanch|das|bees|pachis|pachees|"
        r"एक|दो|तीन|पांच|पाँच|दस|बीस|पच्चीस|पचास|सौ))[\s-]+"
        r"(?:हज़ार|हजार|लाख|रुपये|रुपए|hazaar|hazar|lakh|thousand|rupees)"
    ),
    "schedule": r"\b(?:\d{1,2}(?::\d\d)?\s*[ap]\.?m|mornings?|evenings?|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b",
    "refund": r"\b(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|thirty|सात|चौदह|पंद्रह|तीस)[ -]*(?:days?|hours?|weeks?|दिन|घंटे|हफ्ते)|non-refundable|no refunds?|cannot refund|full refund if|only if)\b",
    "warranty": r"\b(?:\d+[ -]*(?:years?|months?|days?)|not covered|covers|excluded)\b",
    "evidence": r"\b(?:report|audit|verified|sample|published|study|certificate)\b|\d+\s*%",
}


_BARE_PRICE = re.compile(r"(?:it(?:'s| is) |(?:the )?(?:fee|price|cost) is )?(\d[\d,]{2,6})(?: only| है)?[.!।]*")
_CLAUSES = re.compile(r"(?<!\brs\.)(?<=[.!?？।])\s+|;|,\s*(?=(?:would|can|do|does|is|are|will|क्या)\s)", re.I)


def _answered(topic: str, text: str) -> bool:
    """Check the answer separately from any subsequent question."""
    for clause in _CLAUSES.split(text):
        part = clause.strip()
        if not part or part.endswith(("?", "？")):
            continue
        if re.search(_DETAIL[topic], part):
            return True
        if topic == "fees":
            # Bare years are ambiguous. Explicit amounts such as ₹1999 match above.
            amount = _BARE_PRICE.fullmatch(part)
            if amount and not 1900 <= int(amount[1].replace(",", "")) <= 2099:
                return True
    return False


@dataclass(frozen=True)
class Exchange:
    topic: str | None = None
    missed: int = 0
    answered: bool = False
    introduced: bool = False
    questions: int = 0
    promised: str | None = None


def replay(history: list[dict], current: str) -> Exchange:
    topic, misses, introduced, streak = None, 0, False, 0
    answered = False
    promised = None
    for message in [*history, {"role": "user", "content": current}]:
        text = (message.get("content") or "").casefold().replace("’", "'").strip()
        if message.get("role") == "assistant":
            if answered or re.search(r"\b(?:never mind|leave it|forget that|got it)\b", text):
                topic, misses, answered = None, 0, False
            question = bool(_QUESTION.search(text))
            streak = streak + 1 if question else 0
            if question:
                # Prefer the question itself over a preceding acknowledgment.
                clause = re.split(r"[.!।]\s+", text)[-1]
                found = next((k for k, pattern in _TOPICS.items() if re.search(pattern, clause)), None)
                if found and found != topic:
                    topic, misses = found, 0
        elif message.get("role") == "user":
            introduced |= bool(_RECOGNITION.search(text))
            if re.search(r"\b(?:i'll|i will|we'll|we will) (?:send|share|email|forward)\b", text):
                promised = next((k for k, pattern in _TOPICS.items() if re.search(pattern, text)), topic)

            if topic:
                answered = _answered(topic, text)
                if not answered and _PRESSURE.search(text):
                    misses += 1
    return Exchange(topic, misses, answered, introduced, streak, promised)


@dataclass(frozen=True)
class Move:
    kind: str
    instruction: str
    ignored: int = 0


def decide(exchange: Exchange, text: str, signals: SyncTurnSignals, *,
           busy: bool, callback: bool, buyer_cut_in: bool, shared: str) -> Move:
    text = text.casefold().replace("’", "'").strip()
    topic = exchange.topic
    if signals.severe_disrespect_or_spam_push or signals.explicit_call_end_requested or signals.polite_disqualification_exit:
        return Move("exit", "Respect the closing decision. No new question.")
    if callback:
        return Move("schedule", "Decide only availability. If accepting, confirm the exact time and finish. Otherwise decline or counter.")
    if signals.final_farewell:
        return Move("exit", "Acknowledge the goodbye and stop. No new questions, pitch or negotiation.")
    if signals.consecutive_repeat_count or signals.off_topic_or_trolling:
        return Move("boundary", "Respond to the repetition or diversion itself. Don't reward it with another product question.")
    if buyer_cut_in:
        return Move("interrupt", "Cut straight to the one point that made you interrupt. Don't restart the conversation.")
    if _REPAIR.search(text):
        return Move("repair", "Use the correction going forward. If it materially changes the deal, check just that point. A minor correction needs no confrontation.")
    if _PERMISSION.search(text):
        return Move("permission", "Answer the request for time only. Give or withhold the floor in a few words. No discovery question.")
    if _ACK.fullmatch(text) and topic:
        return Move("clarify", f"Check whether the short reply answers your {topic} question. If it does, accept the answer. Otherwise wait for the missing detail.")
    if topic and exchange.answered:
        return Move("absorb", f"You heard specifics about {topic}. If they asked a follow-up, answer it directly. Otherwise a few words of acknowledgment are enough. Do not repeat your question. A claim isn't verified proof.")
    if topic and exchange.missed and (_PRESSURE.search(text) or signals.asked_to_close):
        return Move("pushback", f"The pitch skipped your {topic} question. Insist on a straight answer. If this keeps happening, set a boundary.", exchange.missed)
    if _ACK.fullmatch(text):
        return Move("listen", "This is a listening cue or a short answer. Use the preceding exchange to tell which. Don't pretend the line dropped. Finish your thought if invited.")
    if shared and re.search(r"\b(?:sent|shared|see it|received|got it|check it|open it)\b", text):
        if busy:
            return Move("defer_reading", "Distinguish delivery from reading. Defer review while occupied. Do not claim to have read the file.")
        return Move("review", "React to receipt. If reviewing, check one relevant detail against what was said. Do not recite the file.")
    if exchange.promised and not shared and signals.asked_to_close:
        return Move("promise", f"You were promised material about {exchange.promised}. A promise is not delivery. If still needed, ask to see it before deciding.")
    if _QUESTION.search(text):
        return Move("answer", "Answer just the part you'd actually share. For a simple question, stop after the answer. No automatic counterquestion.")
    if busy:
        return Move("limited", "Keep the time limit you set. Let them get to the point or end the exchange.")
    if exchange.questions >= 2:
        return Move("react", "Give your view or let the caller continue. Avoid conducting an interview.")
    if topic:
        return Move("pending", f"Your question about {topic} is still open. Allow clarification. If they change subjects, bring it back naturally.")
    return Move("evaluate", "Decide privately whether this changes anything for you. A brief reaction, a relevant personal detail, or one genuine doubt is enough.")


_FAREWELL = {
    "english": "All right. Thanks, bye.", "hinglish": "Theek hai, thanks. Bye.",
    "hindi": "ठीक है, धन्यवाद।", "tamil": "சரி, நன்றி.", "telugu": "సరే, ధన్యవాదాలు.",
    "kannada": "ಸರಿ, ಧನ್ಯವಾದಗಳು.", "bengali": "আচ্ছা, ধন্যবাদ।", "marathi": "ठीक आहे, धन्यवाद.",
    "gujarati": "સારું, આભાર.", "malayalam": "ശരി, നന്ദി.", "punjabi": "ਠੀਕ ਹੈ, ਧੰਨਵਾਦ।",
    "odia": "ଠିକ ଅଛି, ଧନ୍ୟବାଦ।",
}


def shape_reply(raw: str, scope: str, language: str) -> str:
    """Bound specific phone moves at thought boundaries. Never edit a callback."""
    if not scope:
        return raw
    if scope == "farewell":
        if len(raw.split()) <= 12 and not re.search(r"[?？]", raw) and re.search(
            r"\b(?:goodbye|bye|take care|thanks|thank you)\b|धन्यवाद|நன்றி", raw, re.I
        ):
            return raw
        return _FAREWELL.get(language, "Goodbye.")
    if language != "english":
        return raw
    parts = re.split(r"(?<=[.!?।])\s+(?!\d+\.)", raw.strip())
    if len(parts) < 2:
        return raw
    # Never lose a condition, correction, counteroffer, or explicit stop.
    if re.search(r"\b(?:unless|provided|if|only|actually|i mean|correction|except|instead|don['’]t call|stop calling|goodbye|bye|call back|call me|tomorrow)\b", raw, re.I):
        return raw
    first = parts[0]
    if re.search(r"\b(?:mr|mrs|ms|dr|rs|e\.g|i\.e|a\.m|p\.m)\.$", first, re.I):
        return raw
    if scope == "permission":
        # Prefer the actual time allowance over an incidental account of the day.
        if len(parts) >= 3 and re.fullmatch(r"(?:please )?make it quick[.!]?", parts[-1], re.I):
            if re.search(r"\b(?:have|got)\b.{0,20}\bminutes?\b", parts[-2], re.I):
                return parts[-2]
        if re.search(r"\b(?:quick|go ahead|minutes?|busy|seconds?|talk|bataiye|boliye)\b", first, re.I):
            return first
    if scope == "short_answer" and len(first.split()) >= 4 and parts[1].endswith("?"):
        return first
    if scope == "absorb" and len(first.split()) >= 6 and re.search(r"₹|\d", first):
        return first
    if scope == "pushback" and len(parts) >= 3 and parts[1].endswith("?"):
        return " ".join(parts[:2])
    return raw
