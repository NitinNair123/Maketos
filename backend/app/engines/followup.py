"""Conservative, deterministic callback agreements and calendar drafts."""
import re
from datetime import datetime, timedelta, timezone

from app.engines.callback_languages import explicit_native_acceptance

IST = timezone(timedelta(hours=5, minutes=30))
_CLOCK = re.compile(r"(?<![\d:])([01]?\d|2[0-3])(?::([0-5]\d))?\s*(a\.?m\.?|p\.?m\.?)?(?![\w:])", re.I)
_DURATION = re.compile(r"\b(\d+)[ -]*(?:minutes?|mins?|m)\b", re.I)
_DAY = re.compile(r"\b(today|tomorrow|\d{4}-\d{2}-\d{2})\b", re.I)


def parse_slot(text: str, anchor: datetime) -> datetime:
    """Require a day and an unambiguous clock. Never infer AM vs PM."""
    text = text.lower()
    for word in ("कल", "நாளை", "రేపు", "ನಾಳೆ", "আগামীকাল", "उद्या", "કાલે", "നാളെ", "ਕੱਲ੍ਹ", "କାଲି", "kal"):
        text = re.sub(r"(?<!\S)" + word + r"(?=\s|$)", "tomorrow", text)
    text = re.sub(r"(?:शाम|shaam|மாலை)\s+(\d{1,2})(?:\s*(?:बजे|baje|மணிக்கு))?", r"\1 pm", text)
    days = _DAY.findall(text)
    clocks = list(_CLOCK.finditer(_DAY.sub("", _DURATION.sub("", text))))
    if (len(days) != 1 or len(clocks) != 1 or
            re.search(r"\b(?:utc|gmt|[pecm][ds]t|bst|cet|dubai|london|instead|between|after|before|or)\b|[+-]\d\d:\d\d", text)):
        raise ValueError("Give one date and time in India time, e.g. tomorrow at 6 pm IST.")
    day = days[0]
    date = anchor.astimezone(IST).date()
    if day == "tomorrow":
        date += timedelta(days=1)
    elif day != "today":
        date = datetime.strptime(day, "%Y-%m-%d").date()
    hour, minute, period = clocks[0].groups()
    h = int(hour)
    if period and 1 <= h <= 12:
        h = h % 12 + (12 if period.startswith("p") else 0)
    elif period or minute is None or (h <= 12 and not hour.startswith("0")):
        raise ValueError("Please specify AM or PM, e.g. tomorrow at 6 pm IST.")
    return datetime(date.year, date.month, date.day, h, int(minute or 0), tzinfo=IST)


def duration_minutes(text: str, default: int = 30) -> int:
    durations = _DURATION.findall(text)
    if len(durations) > 1 or re.search(r"\b(?:hours?|hrs?)\b|\d+\s*(?:-|to)\s*\d+\s*min", text, re.I):
        raise ValueError("Give one duration in minutes.")
    value = int(durations[0]) if durations else default
    if not 1 <= value <= 480:
        raise ValueError("Use a duration between 1 and 480 minutes.")
    return value


def agreement(offer: str, reply: str, now: datetime) -> dict | None:
    """Called only after detecting a callback proposal. Accept a narrow affirmative grammar."""
    try:
        slot = parse_slot(offer, now)
        duration = duration_minutes(offer)
    except ValueError:
        return None
    if slot <= now or re.search(r"\b(?:not|never|don't|can't|if|unless|maybe|won't|cannot)\b", offer, re.I):
        return None
    answer = reply.lower().strip(" .!,।").replace("’", "'")
    if explicit_native_acceptance(answer):
        answer = "yes"
    if "?" in answer:
        return None
    # Only strip the exact offered date/time. Other times or conditions block closure.
    time = slot.strftime("%I:%M %p").lower().lstrip("0")
    if slot.minute == 0:
        time = time.replace(":00", "")
        spoken = "twelve one two three four five six seven eight nine ten eleven".split()[slot.hour % 12]
        answer = re.sub(r"\b" + spoken + r"\b(?!\s*[ap]m)", "TIME", answer)
    answer = re.sub(r"\b" + time.replace(" ", r"\s*") + r"\b", "TIME", answer)
    if day := _DAY.search(offer):
        answer = re.sub(r"\b" + re.escape(day[1].lower()) + r"\b", "DAY", answer)
    answer = re.sub(r"[,.!—\s]+", " ", answer).strip()
    # A concrete agenda item for the agreed call is distinct from a prerequisite.
    agenda = re.search(
        r" (?:but |and )?(?:i'll need|i need|please bring|please have|bring|have) "
        r"(?:the )?(?:written )?(refund terms|refund policy|pricing|brochure|comparison|sla)"
        r"(?: ready)? (?:on|for|during) (?:that|the|our) call(?: not just verbal promises)?$",
        answer,
    )
    if agenda:
        answer = answer[:agenda.start()]
    if not re.fullmatch(
        r"(?:(?:yes|yeah|sure|okay|ok|fine|great|perfect) )?"
        r"(?:(?:that|it|DAY|TIME|DAY at TIME|DAY TIME|TIME DAY) )?"
        r"(?:(?:is |sounds )?(?:fine|good|okay|ok|perfect|great)|works(?: for me)?|yes|yeah|sure|"
        r"(?:please )?call(?: me)?(?: back)?(?: DAY)?(?: at TIME| then)?|ठीक है|சரி)"
        r"(?: (?:please )?call(?: me)?(?: back)?(?: DAY)?(?: at TIME| then)?)?"
        r"(?: (?:thanks|thank you|bye|goodbye|talk then|speak then))*", answer
    ):
        return None
    result = {"status": "accepted", "start": slot.isoformat(), "minutes": duration}
    if agenda:
        result["agenda"] = agenda[1]
    return result
