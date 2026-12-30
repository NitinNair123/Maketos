"""Short, replayable acting directions. Only fixed labels enter the system message."""
from app.engines.buyer_dialogue import Exchange, Move, replay


def lead_direction(psych, returning: bool) -> str:
    if returning:
        return ("RETURN CALL: Start from the last actual conversation. Remember outstanding promises. "
                "Do not ask for another introduction or imply a contract was signed.")
    if psych.call_type == "warm_inbound":
        return ("WARM INBOUND: You personally requested information. Never deny the enquiry. "
                "Recognize the subject once the caller identifies it. Let one genuine reason for asking "
                "surface naturally, without inventing urgency. Interest is not agreement.")
    return ("COLD OUTBOUND: This is an unexpected approach, not a mistaken number. If the caller says "
            "you enquired, correct them once. Don't mention a product before they do. Stay for a relevant "
            "reason, open up if it helps, and avoid repeatedly demanding an introduction.")


def _rhythm(psych) -> str:
    style = {
        "blunt_short": "Prefer a fragment or one short phrase. A pause can be the whole reaction.",
        "moderate": "Answer in one breath. Leave room for the caller to respond.",
        "talkative": "Add a personal detail when relevant, then yield. Small talk can still be short.",
    }[psych.verbosity]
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
        "If accepting a callback, confirm the actual day and time and end there. Never add a new objection after goodbye.",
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
