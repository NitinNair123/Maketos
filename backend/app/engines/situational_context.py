"""Short-lived, buyer-stated circumstances used by the speaker and coach.

Only fixed categories are returned; raw transcript text never becomes an
instruction. Unknown wording is intentionally ignored.
"""

import re


_RESOLVED = re.compile(
    r"\b(?:no longer driving|not driving (?:anymore|now)|finished driving|"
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
    r"swamped with work)\b", re.I
)


def recent_buyer_situation(history: list[dict[str, str]] | None) -> str | None:
    """Read at most three recent buyer turns; newer explicit resolution wins."""
    buyer_turns = [m.get("content", "") or "" for m in (history or []) if m.get("role") == "assistant"][-3:]
    for text in reversed(buyer_turns):
        if _RESOLVED.search(text):
            return None
        if _DRIVING.search(text):
            return "driving"
        if _OCCUPIED.search(text):
            return "occupied"
    return None


def situation_prompt(situation: str | None) -> str:
    if situation == "driving":
        return ("You recently said you are driving. Keep this situation in mind: "
                "keep replies brief, and if a callback is agreed, normally wrap up. "
                "If your circumstances change, say so naturally; do not invent new facts.")
    if situation == "occupied":
        return ("You recently said you are occupied or pressed for time. Keep this in mind: "
                "be brief, and if a callback is agreed, normally wrap up. "
                "If your circumstances change, say so naturally; do not invent new facts.")
    return ""
