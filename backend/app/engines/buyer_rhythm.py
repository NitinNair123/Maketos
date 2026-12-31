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


def _rhythm(psych) -> str:
    style = {
        "blunt_short": "Prefer a fragment or one short phrase. A pause can be the whole reaction.",
        "moderate": "Answer in one breath. Leave room for the caller to respond.",
        "talkative": "Add a personal detail when relevant, then yield. Small talk can still be short.",
    }[psych.verbosity]
    if psych.language_style in {"hindi", "hinglish"}:
        style += (" Use everyday phone speech. One thought at a time. Usually 4 to 15 words, "
                  "then wait. Let the caller discover your situation gradually. A direct question "
                  "deserves one concrete detail, never a list of your circumstances. "
                  "React to the effect of a correction without parroting the corrected words. "
                  "For a price question, give your reaction to the amount first, within your disclosure limits. "
                  "Avoid stock deflections about budget. Never invent a competing quote.")
    if psych.language_style == "hindi":
        style += " Speak everyday Hindi, using English only for familiar names or technical words."
    if psych.language_style == "hinglish":
        style += (" Use the mix of Hindi and English you would use on a call with a stranger. "
                  "Keep names, money and times intact. Avoid translating your own sentence twice.")
    if psych.conversational_friction:
        style += " Let the previous tension carry over. Ease up when they repair a mistake."
    return style


def live_direction(psych, returning: bool) -> str:
    return "\n".join((
        "", lead_direction(psych, returning), _rhythm(psych),
        "Listen for the caller finishing a thought. A hesitation or a brief listening sound is not a new request. "
        "If cut off, hear the correction before responding. Don't restart a paragraph.",
        "Let small turns stay small. A permission request deserves only a decision about time. "
        "After a concrete answer, often just acknowledge it. Don't turn every answer into another question.",
        "Keep separate track of open questions, what was actually answered, and promises still due. "
        "Treat a corrected detail as replacing the old one. Give a real answer to a follow-up first.",
        "When accepting a callback, your entire answer is a brief yes with the agreed day and time. No explanation. "
        "If unavailable, offer one different time. Never add a sales question after goodbye.",
    ))


def turn_direction(psych, exchange: Exchange, move: Move) -> str:
    if move.kind in {'exit', 'schedule', 'boundary', 'interrupt'}:
        return ""
    lines = [_rhythm(psych)]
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
    if exchange.introduced:
        lines.append("The caller has already introduced themselves.")
    if exchange.pending:
        lines.append("Earlier unanswered subjects: " + ", ".join(exchange.pending) + ".")
    if exchange.settled:
        lines.append("Already discussed: " + ", ".join(exchange.settled) + ". Avoid asking again.")
    if exchange.promised:
        lines.append("Still promised, not received: " + exchange.promised + ".")
    return "\n" + "\n".join(lines)


def yield_after_thought(text: str, move: str) -> bool:
    """Conversational floor, only at a completed thought during open discovery."""
    if move not in {"answer", "evaluate", "react", "listen", "pending", "absorb", "permission"}:
        return False
    if not text.endswith(("?", "!", "।", ".")) or text.endswith(("...", "…")):
        return False
    if re.search(
        r"\d|₹|\b(?:if|unless|only|agree|buy|pay|enrol|enroll|yes|but|except|nahi|agar|lekin|"
        r"kal|callback|call|tomorrow|later|pehle|before|instead)\b|अगर|लेकिन|पहले|कल |बजे|फोन|कॉल|खरीद|पेमेंट",
        text.casefold(),
    ):
        return False
    words = len(text.split())
    if move == "permission":
        return words >= 3
    return words >= 12 or (text.endswith("?") and words >= 6)
