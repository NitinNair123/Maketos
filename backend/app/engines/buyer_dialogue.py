"""Public dialogue evidence, replayable on reconnect and rewind.

Only fixed labels and directives leave this module. A topic mention alone is
not proof, and these decisions never grant permission to buy or disclose.
"""
import re
from dataclasses import dataclass

from app.engines.offer_parser import SyncTurnSignals

_TOPICS = {
    "support": r"\b(?:doubts?|mentors?|support|tutors?|madad|sawaal)\b|डाउट|सवाल|सहायता|मदद|सपोर्ट|मेंटर",
    "refund": r"\b(?:refunds?|money back|cancellation)\b|रिफंड|रिफ़ंड|पैसे वापस|பணம் திரும்ப",
    "warranty": r"\b(?:warranty|replacement|repair)\b|वारंटी",
    "fees": r"\b(?:price|pricing|fees?|cost|charges?|how much(?! (?:time|longer))|kitna paisa|kitna hoga|kitna(?=\s*[?？]*$)|daam|keemat)\b|कीमत|फ़ीस|फीस|दाम|விலை|ధర|വില|দাম|કિંમત|ಬೆಲೆ|किंमत|ਕੀਮਤ|ଦାମ",
    "schedule": r"\b(?:timings?|schedule|what time|which days?|weekdays?|weekends?|weekend batch|kitna time|kitne baje)\b|कितने बजे|कितना समय|समय|टाइमिंग|वीकेंड",
    "evidence": r"\b(?:proof|evidence|results|case stud(?:y|ies)|references?)\b|सबूत",
}
_QUESTION = re.compile(r"[?？]|कितन[ेीा]|क्या|कब|कैसे|कौन|कहाँ|\b(?:tell me|what|when|how|which|why|please explain|show me|kitna)\b")
_PRESSURE = re.compile(r"\b(?:buy now|sign up|pay now|abhi kharid|abhi payment|aaj hi le lo|bharosa rakho|last chance|limited time|enroll now|trust me|best in|guaranteed success|act now|only today)\b|अभी खरीद|अभी पेमेंट|आज ही ले लो|भरोसा रख")
_PERMISSION = re.compile(r"\b(?:good time|bad time|can (?:i|we) (?:take|have|talk|speak|explain)|do you have (?:a |one |\d+ )?(?:minute|second|moment)|got a (?:minute|moment)|free to talk|baat kar sakte|ek minute milega|abhi free|time hai|(?:do|two|2) minutes? (?:free|hain|hai))\b|बात कर सकते|समय है|मिनट मिलेगा|मिनट (?:फ्री|बात)|minute (?:फ्री|बात|free)")
_ACK = re.compile(r"(?:ok(?:ay)?|right|sure|yes|no|go on|i see|got it|h+m+|uh huh|haan|ji|accha|ठीक है|हाँ|சரி)[.! ,…]*")
_REPAIR = re.compile(r"\b(?:i meant|sorry i meant|my mistake|let me correct|correction|i misspoke|sorry that was|i got that wrong|mera matlab|galti se|sahi daam|sorry mera)\b|मेरा मतलब|गलती से|माफ़ कीजिए")
_RECOGNITION = re.compile(r"\b(?:calling from|i am .{1,30} from|i'm .{1,30} from|this is .{1,30} from|speaking from|here from|se (?:bol|baat) (?:raha|rahi))\b|से (?:बोल|बात कर) रह")
_DETAIL = {
    "support": (
        r"(?:हर दिन|रोज़?) (?:mentor|tutor|support|doubt)|"
        r"\b(?:no (?:live )?support|(?:no|without) (?:mentors?|tutors?)|(?:answers?|reply|replies|respond) (?:within|in) \d+ (?:minutes?|hours?)|"
        r"(?:daily|every (?:day|evening)|roz|24/7) (?:live )?(?:mentors?|tutors?|doubt|support)|"
        r"(?:mentors?|tutors?) (?:will )?(?:answer|respond|reply|call)|(?:live|daily) doubt[- ]solving)\b"
        r"|(?:हर दिन|रोज़?|प्रतिदिन) (?:लाइव )?(?:डाउट|मेंटर|सवाल)|(?:घंटे|मिनट) में (?:जवाब|उत्तर)"
    ),
    "fees": (
        r"(?:₹|rs\.?|inr)\s*\d|\d[\d,]*\s*(?:rupees|k\b|per month|a month|रुपये|रुपए)"
        r"|\b(?:free of charge|no charge|no extra fee)\b"
        r"|(?:\d+|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|"
        r"thirty|forty|fifty|hundred|ek|do|teen|paanch|das|bees|pachis|pachees|"
        r"एक|दो|तीन|पांच|पाँच|दस|बीस|पच्चीस|पचास|सौ))[\s-]+"
        r"(?:हज़ार|हजार|लाख|रुपये|रुपए|hazaar|hazar|lakh|thousand|rupees)"
    ),
    "schedule": r"शनिवार|रविवार|वीकेंड|\bweekends?\b|सुबह|शाम|\d+\s*बजे|\b(?:subah|shaam|\d+ baje|\d{1,2}(?::\d\d)?\s*[ap]\.?m|mornings?|evenings?|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b",
    "refund": r"\b(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|thirty|सात|चौदह|पंद्रह|तीस)[ -]*(?:days?|hours?|weeks?|दिन|घंटे|हफ्ते)|non-refundable|no refunds?|cannot refund|full refund if|only if)\b",
    "warranty": r"\d+\s*(?:साल|महीने)|\b(?:\d+[ -]*(?:years?|months?|days?)|not covered|covers|excluded)\b",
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
    pending: tuple[str, ...] = ()
    settled: tuple[str, ...] = ()
    reaction: str = "neutral"
    repeated_opening: bool = False


_PROMISE = re.compile(
    r"\b(?:(?:i'll|i will|we'll|we will) (?:send|share|email|forward)|"
    r"(?:bhej|share kar) (?:dunga|dungi|denge))\b|भेज (?:दूंगा|दूँगा|दूंगी|दूँगी|देंगे)"
)
_RECEIVED = re.compile(r"\b(?:received it|i (?:have |just )?got the|mil gaya|mil gayi)\b|मिल ग[यई]")
_DROP = re.compile(r"\b(?:never mind|leave it|forget that|got it)\b|रहने दीजिए")
_QUERY_CLAUSE = re.compile(r"(?<=[.!?।？])\s+")


_UNDERSTANDING = re.compile(
    r"\b(?:i (?:hear|understand|see) (?:you|why|your)|that makes sense|fair point|"
    r"samajh (?:gaya|gayi|raha|rahi)|aapki (?:baat|chinta)|sahi keh rahe)\b"
    r"|समझ (?:गया|गई|रहा|रही)|आपकी (?:बात|चिंता)|सही कह रहे"
)
_IMMEDIATE_PAYMENT = re.compile(
    r"(?:अभी|abhi|right now)\s+(?:पेमेंट|payment|भुगतान)\s+(?:कर|करें|करो|karo|kar|karein)"
    r"|\b(?:just pay now|pay right now)\b"
)
_NO_PRESSURE = re.compile(r"नहीं|मत |ज़रूरी नहीं|\b(?:nahi|nahin|mat|not|no need|don't|do not|no pressure)\b")
_DISMISS = re.compile(r"\b(?:forget (?:that|it)|ignore that|just trust me|stop asking|chhodo|bas suno)\b|छोड़िए|बस सुनिए")
_APOLOGY = re.compile(r"\b(?:sorry|apologies|maaf|my mistake)\b|माफ़?|क्षमा")
_OPENING = re.compile(r"^(?:haan|han|ji|dekhiye|achha|accha|sirf|okay|well|हाँ|हां|जी|देखिए|अच्छा|सिर्फ़?)(?=[^\w]|$)")


def replay(history: list[dict], current: str) -> Exchange:
    """Rebuild from public speech so rewind, reconnect and retries stay consistent."""
    pending: dict[str, int] = {}
    settled: dict[str, None] = {}
    promises: dict[str, None] = {}
    introduced, streak = False, 0
    answered: list[str] = []
    openings: list[str] = []
    reaction = "neutral"
    for message in [*history, {"role": "user", "content": current}]:
        text = (message.get("content") or "").casefold().replace("’", "'").strip()
        if message.get("role") == "assistant":
            opening = _OPENING.match(text)
            openings.append(opening[0] if opening else "")
            if _RECEIVED.search(text) and not re.search(
                r"\b(?:not|never|haven't|hadn't|didn't|nahi|nahin)\b|नहीं|नही", text
            ):
                received = [k for k in promises if re.search(_TOPICS[k], text)]
                if not received and len(promises) == 1:
                    received = list(promises)
                for key in received:
                    promises.pop(key)
            if _DROP.search(text) and pending and not _RECEIVED.search(text):
                pending.popitem()
            streak = streak + 1 if _QUESTION.search(text) else 0
            for clause in _QUERY_CLAUSE.split(text):
                if not _QUESTION.search(clause):
                    continue
                for key, pattern in _TOPICS.items():
                    if re.search(pattern, clause):
                        settled.pop(key, None)
                        pending[key] = pending.pop(key, 0)
        elif message.get("role") == "user":
            introduced |= bool(_RECOGNITION.search(text))
            if _PROMISE.search(text):
                keys = [k for k, pat in _TOPICS.items() if re.search(pat, text)]
                for key in keys or list(pending)[-1:]:
                    promises[key] = None
            answered = []
            for key in list(pending):
                if _answered(key, text):
                    # A promise to send the evidence is not evidence itself.
                    if key == "support" and _PROMISE.search(text):
                        continue
                    if key == "evidence" and (_PROMISE.search(text) or re.search(r"\b(?:no|without|not|nahi)\b|नहीं", text)):
                        continue
                    answered.append(key)
                    settled[key] = None
                    del pending[key]
                elif _PRESSURE.search(text) and not _NO_PRESSURE.search(text):
                    pending[key] += 1
            # Empathy, a useful answer, and sales pressure have different effects.
            # Only fixed cues leave this replay. They never change eligibility or scores.
            if (_DISMISS.search(text) or _IMMEDIATE_PAYMENT.search(text) or (
                    _PRESSURE.search(text) and pending)) and not _NO_PRESSURE.search(text):
                reaction = "pressed"
            elif answered and not _PROMISE.search(text):
                reaction = "heard" if _UNDERSTANDING.search(text) else "answered"
            elif _APOLOGY.search(text) or _REPAIR.search(text):
                reaction = "repair"
            elif _UNDERSTANDING.search(text) and pending:
                reaction = "acknowledged"
            elif text:
                reaction = "neutral"
    topic = answered[-1] if answered else next(reversed(pending), None)
    if pending and _PRESSURE.search(current.casefold()):
        topic = next(reversed(pending))
    return Exchange(topic, pending.get(topic, 0), topic in answered, introduced, streak,
                    next(reversed(promises), None), tuple(pending), tuple(settled), reaction,
                    len(openings) >= 2 and bool(openings[-1]) and openings[-1] == openings[-2])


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
        return Move("schedule", "Only answer the scheduling question. If free, your entire reply is one short sentence confirming the exact time. No plans, requests or explanation. If busy, offer one other time. No new sales question.")
    if signals.final_farewell:
        return Move("exit", "Acknowledge the goodbye and stop. No new questions, pitch or negotiation.")
    if signals.consecutive_repeat_count or signals.off_topic_or_trolling:
        return Move("boundary", "Respond to the repetition or diversion itself. Don't reward it with another product question.")
    if buyer_cut_in:
        return Move("interrupt", "Cut straight to the one point that made you interrupt. Don't restart the conversation.")
    if _REPAIR.search(text):
        return Move("repair", "Use the correction going forward. If it materially changes the deal, check just that point. A minor correction needs no confrontation.")
    # "You can speak to our teacher until nine" gives availability, even
    # though its final words can also mean "can we talk?" on their own.
    if (re.search(r"(?:तक|until|till)\s", text)
            and re.search(r"(?:तक |से |के साथ )बात कर सकते|(?:talk|speak) (?:to|with) ", text)
            and not re.search(r"[?？]", text)):
        return Move("absorb", "They gave you the hours of a service. Say only whether those hours help.")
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
    if _QUESTION.search(text) or re.search(
        r"(?:आपके|aapke) (?:बजट|budget) (?:में|mein) (?:फिट|fit) (?:होता है|होगा|hota hai|hoga)[।. ]*$", text
    ):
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


# Only remove a recognizable speed request from an affirmative opening.
# Match the whole aside so a refusal, appointment or other condition survives.
_YES = r"(?:haan|han|ha|ji|yes|sure|okay|हाँ|हां|जी)"
_INVITE = r"(?:boliye|boliye ji|bataiye|bataye|batao|kahiye|poochiye|go ahead|बोलि(?:ए|ये)|बताइ(?:ए|ये)|कहिए|पूछिए)"
_QUICK_INVITE = re.compile(
    rf"^(?P<yes>{_YES}[, ]+)?(?:(?:bas|par|lekin|thoda|बस|पर|लेकिन|थोड़ा)\s+){{0,2}}"
    rf"(?:jaldi(?: mein| se)?|जल्दी(?: में| से)?)\s+(?P<invite>{_INVITE})(?=[\s,.!?।]|$)", re.I,
)
_BUSY_PREFACE = re.compile(
    rf"^(?:देखिए[, ]+)?(?:अभी )?(?:तो )?मैं (?:काम में )?(?:व्यस्त|जल्दी में) (?:हूँ|हूं)[।., ]+"
    rf"(?:सीधे )?(?={_INVITE}(?:[\s,.!?।]|$))"
)
_HURRIED_ASIDE = re.compile(
    rf"(?P<answer>(?:{_YES}[, ]+){{0,2}}{_INVITE}|{_YES})[, .!।]+"
    r"(?:(?:bas|par|lekin|thoda|but|please|just|बस|पर|लेकिन|थोड़ा)\s+){0,3}"
    r"(?:jaldi(?: mein| se)?(?: kariyega| kijiye| bataiye| boliye)?|"
    r"जल्दी(?: में| से)?(?: करिएगा| कीजिएगा| कीजिए| बताइए| बोलिए)?|"
    r"(?:(?:jyada|zyada) lamba mat \w+(?: toh)? )?"
    r"(?:(?:main|abhi|thodi|thoda)\s+){0,3}(?:busy|jaldi mein) (?:hoon|hun)|"
    r"(?:मैं )?(?:अभी )?(?:जल्दी में|व्यस्त|busy) (?:हूँ|हूं)|"
    r"thoda (?:time|waqt) hai|(?:ज़्यादा|ज्यादा) टाइम नहीं है|"
    r"make it quick|be quick|i['’]m (?:in a hurry|busy))"
    r"(?:[, ]+(?:bas jaldi boliye|main (?:thodi )?busy hoon|busy हूँ))?[.!।]*", re.I,
)


def _unhurried_opening(raw: str) -> str:
    text = raw.strip()
    if len(text) > 160:
        return raw
    text = _BUSY_PREFACE.sub("", text, count=1)
    text = _QUICK_INVITE.sub(r"\g<yes>\g<invite>", text, count=1)
    if match := _HURRIED_ASIDE.fullmatch(text):
        answer = match["answer"]
        return answer + ("।" if "।" in text else ".")
    return text


def shape_reply(raw: str, scope: str, language: str) -> str:
    """Bound specific phone moves at thought boundaries. Never edit a callback."""
    if not scope:
        return raw
    if scope == "unhurried_permission":
        # Both normal and speculative speech pass through here before captions and TTS.
        raw = _unhurried_opening(raw)
        # Let a short, relevant "what's this about?" survive the generic sentence trim.
        if re.search(r"(?:kis baare mein|kya baat hai|किस बारे में(?: है)?|क्या बात है|what[’\x27]s this about)[?.।]*$", raw, re.I):
            return raw
        scope = "permission"
    if scope == "farewell":
        if len(raw.split()) <= 12 and not re.search(r"[?？]", raw) and re.search(
            r"\b(?:goodbye|bye|take care|thanks|thank you)\b|धन्यवाद|நன்றி", raw, re.I
        ):
            return raw
        return _FAREWELL.get(language, "Goodbye.")
    if language in {"hindi", "hinglish"}:
        # Keep a direct permission reply. Never clip a condition or a counteroffer.
        first, *tail = re.split(r"(?<=[.!?।])\s+", raw.strip())
        if scope != "permission" or not tail:
            return raw
        if re.search(
            r"(?:[0-9०-९₹]|मिनट|सेकंड|लेकिन|पर |अगर|नहीं|बस |बाद|कल|अभी|बजे|पहले|कॉल|फोन|जल्दी|"
            r"\b(?:one|two|five|ek|do|paanch|second|minutes?|time|lekin|magar|agar|par|but|if|"
            r"unless|only|before|later|after|call|don't|no|not|nahi|kal|baad|abhi|pehle|busy|jaldi)\b)",
            " ".join(tail), re.I,
        ):
            return raw
        if re.fullmatch(
            r"(?:(?:हाँ|हां|जी|haan|ha|ji|yes|okay)[, ]+)*(?:बोलिए|बताइए|बताइये|बोलिये|"
            r"boliye|boliye ji|bataiye|batao|go ahead)[.!।]*", first, re.I,
        ):
            return first
        return raw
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
