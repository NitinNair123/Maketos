"""Short, replayable acting directions. Only fixed labels enter the system message."""
import re

from app.engines.buyer_dialogue import Exchange, Move, replay


def lead_direction(psych, returning: bool) -> str:
    if returning:
        return ("RETURN CALL: Start from the last actual conversation. Remember outstanding promises. "
                "Do not ask for another introduction or imply a contract was signed.")
    if psych.call_type == "warm_inbound":
        return ("WARM INBOUND: You personally requested information. Never deny the enquiry. "
                "Recognize the subject once the caller identifies it. Let one genuine reason for asking "
                "surface naturally, without inventing urgency. Interest is not agreement.")
    return ("COLD OUTBOUND: This is an unexpected approach, not a mistaken number. Keep that history private. "
            "Never volunteer a denial of interest or enquiry. Only correct a direct claim that you requested "
            "this call. Don't mention a product before they do. Stay for a relevant "
            "reason, open up if it helps, and avoid repeatedly demanding an introduction.")


_STYLE = {
    "practical": "Weigh tradeoffs privately. Say what changes in your day, then pause. Let the seller solve it.",
    "reflective": "Think aloud briefly. Let an unexpected detail change your view mid-thought. Prefer observations to questions.",
    "reserved": "Offer one detail at a time. Show doubt through a shorter answer. Share more only after a useful reply.",
    "inquisitive": "Ask how or when only if it matters. Answer their question before asking one.",
}
_REACTIONS = {
    "pressed": "You felt dismissed. Become more clipped. Hold the unresolved boundary without a new objection.",
    "repair": "Soften a little. Say what bothered you before the apology in your own words. No fresh demands.",
    "acknowledged": "They noticed your concern. Let them finish explaining. Sympathy alone leaves the issue open.",
    "heard": "You felt heard. Show that you understood the specific answer, even if the answer disappoints you.",
    "answered": "React to the consequence of their answer. A clear answer can still be a poor fit.",
}


# One goal per exchange. These cues describe the job of the reply, never the
# words to speak. Don't use them to clear an objection or authorise a deal.
_CHOICE = re.compile(r"\b(?:or|ya)\b|(?:^|\s)या(?:\s|$)", re.I)
_TERMS = re.compile(
    r"₹|%|फीस|फ़ीस|कीमत|बजट|पेमेंट|पैसे|छूट|खरीद|शर्त|लोन|रिफंड"
    r"|\b(?:price|pay|cost|fees?|payment|budget|terms|buy|purchase|discount|refund|emi|rs|inr|paise)\b",
    re.I,
)


def brief_task(move: Move, words: str) -> str:
    if _TERMS.search(words):
        return ""
    if move.kind == "answer":
        if _CHOICE.search(words):
            return "Choose one option or decline. Give only that preference in a few words."
        return "Answer only what they asked with one concrete detail. Leave the reason for a follow-up."
    if move.kind in {"absorb", "react", "evaluate", "listen"}:
        return "Say in a few words what changes for you. End there. No recap, sales question or second topic."
    return ""


def phone_register(language: str) -> str:
    if language == "hindi":
        return (
            "फ़ोन पर जैसे बोलते हैं वैसे ही बोलिए। छोटे, सीधे बोलचाल के शब्द रखें जैसे ये, वो, बस, कैसे, किससे। "
            "पहले उसी बात का जवाब दें जो सामने वाले ने पूछी है। एक ही बात कहें। पाँच से दस शब्द काफ़ी हैं। जवाब देते ही रुकें। "
            "उन्हीं की बात पर रहें। अंदाज़े को सच की तरह मत बोलिए। किताबी शब्द और दफ़्तर की भाषा से बचिए।"
        )
    if language == "hinglish":
        return ("Phone pe jaise bolte hain, waise hi. Use Roman script. Short, casual, usually under ten words. "
                "Stick to what they just asked. Everyday Hindi with only the English words you'd actually use.")
    return ""


def _rhythm(psych) -> str:
    style = {
        "blunt_short": "Prefer a fragment or one short phrase. A pause can be the whole reaction.",
        "moderate": "Answer in one breath. Leave room for the caller to respond.",
        "talkative": "Let one vivid detail carry your answer. Leave room for follow-up.",
    }[psych.verbosity]
    style += " " + _STYLE[psych.response_style]
    if psych.language_style in {"hindi", "hinglish"}:
        style += (" Address them as aap. One detail is enough. React to the effect of a correction "
                  "without parroting it. For a price question, say how it feels, within your disclosure limits. "
                  "Avoid stock budget deflections or invented quotes. Keep money and times intact.")
    if psych.conversational_friction:
        style += " Let the previous tension carry over. Ease up when they repair a mistake."
    return style


def live_direction(psych, returning: bool) -> str:
    return "\n".join((
        "", lead_direction(psych, returning), _rhythm(psych), phone_register(psych.language_style),
        "Listen to pace and audible hesitation without diagnosing the caller. Give a searching speaker space. "
        "A polite interruption deserves a quick reset. Repeated pressure earns a shorter, firmer reply. "
        "An apology softens your tone. A specific answer resolves only that issue. Relief is audible only when the answer helps.",
        "Vary how you start. Avoid echoing the last words, stock fillers and the same objection twice. "
        "If a detail changes, react to what it means for you first. Sometimes a simple statement is enough.",
        "Listen for the caller finishing a thought. A hesitation or a brief listening sound is not a new request. "
        "If cut off, hear the correction before responding. Don't restart a paragraph.",
        "Speak one short thought, then give up the floor. Permission takes a few words. "
        "Give one personal detail OR ask one question. Stop once you've answered. "
        "When given options, pick one or decline without a speech. Keep conditions that matter.",
        "Remember your own reason for taking this call. Let a specific answer change your next reaction. "
        "Silently track the latest fee and its period, class days, support hours and promises separately. "
        "A correction replaces only the changed fact. A promise is pending until delivered. "
        "Never ask again about a settled point. Keep your family, grade and priorities consistent. "
        "When asked to recall something, give just that exact detail or admit you missed it. "
        "On a fee question react to the value of what you actually heard, drawing on one earlier detail.",
        "At real phone pace, finish in one breath, usually 3 to 9 words. Stop at the first complete thought. "
        "For payment pressure, give one reason for your answer, then wait. Drop preambles and recaps. "
        "After a correction or apology, continue from the point that mattered to you. Plain speech only.",
        "A callback only schedules a conversation. For one proposed time, decide before speaking. "
        "Assume you're free unless a conflict was already established. Never invent a class, test or errand. "
        "Accept by saying the same day and hour plus permission to call, in one natural sentence. Then stop. "
        "If occupied, decline directly without a leading yes. If the time is ambiguous, ask which time. "
        "Leave all product concerns for the next call.",
    ))


def turn_direction(psych, exchange: Exchange, move: Move) -> str:
    if move.kind in {'exit', 'schedule', 'boundary', 'interrupt'}:
        return ""
    lines = [_rhythm(psych)]
    if exchange.reaction in _REACTIONS:
        lines.append(_REACTIONS[exchange.reaction])
    if exchange.repeated_opening:
        lines.append("Begin directly with the point. Drop the recurring introductory phrase.")
    if exchange.settled:
        lines.append("Already addressed: " + ", ".join(exchange.settled) +
                     ". Don't ask again without a contradiction. This is not verification.")
    if exchange.pending:
        lines.append("Still open: " + ", ".join(exchange.pending) +
                     ". You need not raise all of these now.")
    if move.kind in {"absorb", "permission", "react", "listen"}:
        lines.append("A few words can be enough. Stop after the reaction unless they asked you something.")
    elif move.kind == "answer":
        lines.append("Start with the answer itself. A simple answer needs no explanation.")
    if exchange.questions >= 2 and move.kind not in {"pending", "pushback", "clarify"}:
        lines.append("You've asked several questions. State your own view this time, then listen.")
    if exchange.promised and move.kind not in {"review", "defer_reading"}:
        lines.append(f"The caller promised information about {exchange.promised}. Don't assume it arrived.")
    return "\n" + "\n".join(lines)


def resume_direction(history: list[dict]) -> str:
    """Restore unresolved subjects even when the raw turns have left the context window."""
    exchange = replay(history, "")
    lines = ["Continue the same call. Skip greetings and pick up where you left off."]
    if exchange.reaction in _REACTIONS:
        lines.append(_REACTIONS[exchange.reaction])
    if exchange.introduced:
        lines.append("The caller has already introduced themselves.")
    if exchange.pending:
        lines.append("Earlier unanswered subjects: " + ", ".join(exchange.pending) + ".")
    if exchange.settled:
        lines.append("Already discussed: " + ", ".join(exchange.settled) + ". Avoid asking again.")
    if exchange.promised:
        lines.append("Still promised, not received: " + exchange.promised + ".")
    return "\n" + "\n".join(lines)


def yield_after_thought(text: str, move: str, *, focus: str = "") -> bool:
    """Conversational floor, only at a completed thought during open discovery."""
    if move not in {"answer", "evaluate", "react", "listen", "pending", "absorb", "permission"}:
        return False
    if not text.endswith(("?", "!", "।", ".")) or text.endswith(("...", "…")):
        return False
    # Grade, age and schedule numbers often occur in a complete answer.
    # This scope excludes negotiations, time bookings, conditions and exits.
    if (focus in {"discovery", "restriction"} and len(text.split()) >= 7
            and not re.search(r"₹|\b(?:if|unless|provided|pay|buy|only if|agar|kal|callback|tomorrow|i agree|rs)\b"
                              r"|अगर|लेकिन अगर|पेमेंट|रुपये|खरीद|कल |बजे", text.casefold())):
        return True
    if re.search(
        r"\d|₹|\b(?:if|unless|only|agree|buy|pay|enrol|enroll|yes|but|except|nahi|agar|lekin|"
        r"kal|callback|call|tomorrow|later|pehle|before|instead)\b|अगर|लेकिन|पहले|कल |बजे|फोन|कॉल|खरीद|पेमेंट",
        text.casefold(),
    ):
        return False
    words = len(text.split())
    if move == "permission":
        return words >= 3
    # A complete direct answer can be quite short. Keep short acknowledgements
    # attached to their follow-up. Never cut halfway through a clause.
    if move in {"answer", "absorb", "react", "evaluate", "listen"}:
        return words >= 5
    return words >= 12 or (text.endswith("?") and words >= 6)


def repeats_restriction(question: str, caller: str) -> bool:
    """Recognize a short verbatim echo. Retain clarification, conditions and numbers."""
    if not question.endswith("?") or re.search(r"[0-9०-९₹]|\b(?:if|not|no|unless|nahi|agar|kal)\b|नहीं|अगर|कल ", question.casefold()):
        return False
    def terms(text):
        normalized = re.sub(r"[^a-z\u0900-\u097f]+", " ", text.casefold().replace("।", " ").replace("शनिवार और रविवार", "शनिवार रविवार")).split()
        return [_ALIASES.get(w, w) for w in normalized if w not in {"pe", "par", "पे", "पर", "on"}]
    words = terms(question)
    if not (2 <= len(words) <= 4 and words[0] == "only"):
        return False
    source = terms(caller)
    return any(source[i:i+len(words)] == words for i in range(len(source)))


_ALIASES = {
    "सिर्फ": "only", "सिर्फ़": "only", "sirf": "only", "केवल": "only",
    "weekends": "weekend", "वीकेंड": "weekend", "वीकेंड्स": "weekend",
}
