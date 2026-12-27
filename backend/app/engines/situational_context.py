"""Session-scoped, buyer-stated circumstances used by the speaker and coach.

Only fixed categories are returned; raw transcript text never becomes an
instruction. Unknown wording is intentionally ignored.
"""

import re
from dataclasses import dataclass


_RESOLVED = re.compile(
    r"\b(?:just parked|not (?:in|on) (?:a |an |the )?(?:meeting|call|standup)|no longer driving|not driving (?:anymore|now)|finished driving|"
    r"(?:i(?:'ve| have) )?parked (?:now|the car)|out of (?:the |my |a )?meeting|"
    r"(?:meeting|call) (?:is )?(?:over|finished)|(?:i(?:'m| am) )?not busy (?:anymore|now)|"
    r"(?:i(?:'m| am) )?free (?:now|again))\b", re.I
)
_DRIVING = re.compile(r"\b(?:i(?:'m| am) driving|driving right now|behind the wheel)\b", re.I)
_OCCUPIED = re.compile(
    r"\b(?:i(?:'m| am) in a meeting|in a meeting right now|"
    r"(?:in the middle of|on|in) (?:a |an |the )?(?:\w+ ){0,3}(?:call|meeting|stand[ -]?up)|"
    r"(?:i(?:'m| am) )?between meetings(?: right now)?|"
    r"(?:in the middle of |i(?:'m| am) )?dropping (?:my |the )?(?:son|daughter|child|kids) (?:at|off at) school|"
    r"(?:i(?:'m| am) )?(?:really )?pressed for time|(?:i(?:'m| am) )?(?:really |very )?busy (?:right )?now|"
    r"(?:i(?:'ve| have) got|i have|give me|you(?:'ve| have) got) (?:only |about |just )?(?:a|one|two|three|five|[1-5]) minutes? (?:before|until|left|to spare)|"
    r"make it quick|swamped with work)\b", re.I
)


def recent_buyer_situation(history: list[dict[str, str]] | None) -> str | None:
    """Replay persisted buyer turns so reconnects and rewinds use the same evidence."""
    buyer_turns = [m.get("content", "") or "" for m in (history or []) if m.get("role") == "assistant"]
    for text in reversed(buyer_turns):
        text = text.casefold().replace("’", "'")
        if _RESOLVED.search(text) or any(x in text for x in ("अब फ्री", "अब खाली", "ab free", "இப்போது ஃப்ரீ")):
            return None
        if _DRIVING.search(text) or any(x in text for x in ("गाड़ी चला रहा", "गाड़ी चला रही", "gaadi chala raha", "வண்டி ஓட்டுகிறேன்")):
            return "driving"
        if any(x in text for x in ("मीटिंग में हूँ", "मीटिंग में हूं", "meeting mein hoon", "மீட்டிங்கில் இருக்கிறேன்", "మీటింగ్‌లో ఉన్నాను", "മീറ്റിംഗിലാണ്", "মিটিংয়ে আছি", "મીટિંગમાં છું", "ಮೀಟಿಂಗ್‌ನಲ್ಲಿದ್ದೇನೆ", "मीटिंगमध्ये आहे", "ਮੀਟਿੰਗ ਵਿੱਚ ਹਾਂ", "ମିଟିଂରେ ଅଛି")):
            return "occupied"
        text = re.sub(r"\bon a call with you\b", "", text)
        if _OCCUPIED.search(text):
            return "occupied"
    return None


def situation_prompt(situation: str | None) -> str:
    if situation == "driving":
        return ("You recently said you are driving. Keep this situation in mind: "
                "keep replies brief, and if a callback is agreed, confirm the time and say goodbye without another sales question. "
                "If your circumstances change, say so naturally; do not invent new facts.")
    if situation == "occupied":
        return ("You recently said you are occupied or pressed for time. Keep this in mind: "
                "be brief, and if a callback is agreed, confirm the time and say goodbye without another sales question. "
                "If your circumstances change, say so naturally; do not invent new facts.")
    return ""


@dataclass(frozen=True)
class BuyerContext:
    situation: str | None
    stage: str
    requested_topic: str | None


def buyer_context(history: list[dict[str, str]] | None, flags) -> BuyerContext:
    """Derive public context from the same ordered turns used on replay."""
    stage = "opening"
    if flags.trainee_turns_completed:
        stage = "discovery"
    if flags.need_discovered:
        stage = "evaluation"
    if flags.value_proven and not flags.objections_resolved:
        stage = "objections"
    if flags.value_proven and flags.objections_resolved:
        stage = "decision"
    topic = None
    for item in reversed(history or []):
        if item.get("role") != "assistant":
            continue
        text = (item.get("content") or "").casefold()
        if re.search(r"\b(?:got it|received|never mind|no need|don't send|do not send|already have)\b", text):
            break
        if re.search(r"\b(?:send|share|show|forward)\b", text):
            match = re.search(r"\b(pricing|brochure|refund|comparison|warranty|sla|results|compliance)\b", text)
            topic = match[1] if match else None
            break
    return BuyerContext(recent_buyer_situation(history), stage, topic)


def conversation_guidance(context: BuyerContext, shared: str) -> str:
    guidance = {
        "opening": "Decide whether to give this caller attention.",
        "discovery": "Reveal only the detail they earned with their question.",
        "evaluation": "Weigh this against your own need. Avoid starting discovery over.",
        "objections": "Stay with one unresolved doubt. Let credible evidence change your mind.",
        "decision": "Choose a realistic next step within the closing permissions.",
    }[context.stage]
    if context.requested_topic:
        if context.requested_topic in shared.casefold():
            guidance += " You asked for this material. Check the shared evidence before asking for it again."
        else:
            guidance += f" Remember your request about {context.requested_topic}. Avoid assumed delivery."
    return guidance
