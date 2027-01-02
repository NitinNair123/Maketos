"""Conservative, deterministic callback agreements and calendar drafts."""
import re
from datetime import datetime, timedelta, timezone

from app.engines.callback_languages import explicit_native_acceptance

IST = timezone(timedelta(hours=5, minutes=30))
_CLOCK = re.compile(r"(?<![\d:])([01]?\d|2[0-3])(?::([0-5]\d))?\s*(a\.?m\.?|p\.?m\.?)?(?![\w:])", re.I)
_DURATION = re.compile(r"\b(\d+)[ -]*(?:minutes?|mins?|m)\b", re.I)
_DAY = re.compile(r"\b(today|tomorrow|\d{4}-\d{2}-\d{2})\b", re.I)


# A buyer may repeat tomorrow as "kal ravivaar". Only accept the weekday
# as a restatement of an already proposed date, never as a new date.
_WEEKDAYS = {
    name: index for index, variants in enumerate((
        "monday सोमवार somvar somvaar", "tuesday मंगलवार mangalvar mangalvaar",
        "wednesday बुधवार budhvar budhvaar", "thursday गुरुवार बृहस्पतिवार guruvar guruvaar",
        "friday शुक्रवार shukravar shukravaar", "saturday शनिवार shanivar shanivaar",
        "sunday रविवार ravivar ravivaar",
    )) for name in variants.split()
}
_TOMORROW_WEEKDAY = re.compile(
    r"\btomorrow[\s,]+(" + "|".join(_WEEKDAYS) + r")(?=[\s,।.!?]|$)"
)


_HOURS = {
    word: str(hour)
    for hour, names in enumerate((
        "one ek एक", "two do दो", "three teen तीन", "four chaar char चार",
        "five paanch panch पांच पाँच", "six chhe che chhah छह छः", "seven saat सात",
        "eight aath आठ", "nine nau नौ", "ten das दस", "eleven gyarah ग्यारह", "twelve barah बारह",
    ), 1) for word in names.split()
}
_HOUR = r"(?:\d{1,2}(?::[0-5]\d)?|" + "|".join(_HOURS) + r")"
_LOCAL_TIME = re.compile(
    r"(?<!\w)(शाम|shaam|sham|evening|மாலை|सुबह|subah|morning|दोपहर|afternoon)"
    r"[\s,?？]+(?:(?:at|को|ko)\s+)?(" + _HOUR + r")(?![\w:])(?:\s*(?:बजे|baje|மணிக்கு))?"
)
_AMBIGUITY = re.compile(
    r"\b(?:ya|instead|between|after|before|or|ke baad|se pehle|maybe|agar)\b"
    r"|(?<!\S)या(?=\s)|के बाद|से पहले|साढ़े|सवा |पौने |नहीं|मत कर|अगर|शायद|बदले"
)


def _normal_time(text: str) -> str:
    """Normalize explicit dayparts and numbers without guessing an unspecified meridiem."""
    text = text.casefold().replace("’", "'").translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    text = re.sub(r"(?<!\w)(?:कल|kal|tomorrow)(?!\w)", "tomorrow", text)
    text = text.replace("टुमॉरो", "tomorrow").replace("इवनिंग", "evening")
    # Romanized transcripts can drop the vowel in "baje". Normalize only
    # after an hour so the usual slot, period and consent checks still apply.
    text = re.sub(r"(?<!\w)(" + _HOUR + r")\s*(?:bje|bjey|bajey|bajay)(?!\w)", r"\1 baje", text)

    def repl(m):
        part, value = m.groups()
        hour = _HOURS.get(value, value)
        period = "am" if part in ("सुबह", "morning", "subah") else "pm"
        return hour + " " + period

    return _LOCAL_TIME.sub(repl, text)


def _strip_discussion(text: str) -> str:
    """Only remove a bounded plan after an explicitly repeated clock and sentence break."""
    clauses = re.split(r"(?<=[।.!])\s+", text.strip(), maxsplit=1)
    if len(clauses) != 2 or not re.search(r"(?:\d|\b(?:am|pm|baje)\b|बजे)", clauses[0]):
        return text
    tail = re.sub(r"[,!।.\s]+", " ", clauses[1]).strip()
    # A concrete thought about using the product or discussing it with family
    # cannot change the appointment. Unrecognized continuations stay intact.
    plan = (
        r"तब तक मैं (?:बाकी |दूसरी )?(?:चीज़ें|चीजें|विकल्प|डिटेल्स|जानकारी) (?:भी )?देख (?:लूँगा|लूंगा|लूँगी|लूंगी)"
        r"|तब तक मैं (?:थोड़ा |थोड़ा )?सोच (?:लूँगा|लूंगा|लूँगी|लूंगी)"
        r"(?: कि (?:ये |यह )?(?:वीकेंड वाली |ऑनलाइन )?(?:क्लासेस|क्लास|कोर्स) काम कैसे (?:करेंगी|करेगा|करेगी))?"
        r"|तब तक मैं (?:ये |यह )?(?:भी )?देख (?:लूँगा|लूंगा|लूँगी|लूंगी) कि "
        r"(?:बच्चा|बेटा|बेटी) (?:खुद )?(?:कितना|कितनी) (?:serious|सीरियस|गंभीर|interested|तैयार) है"
        r"|tab tak (?:main |mai )?(?:father|mother|parents|family|papa|mummy|ghar walon) se "
        r"(?:bhi )?(?:discuss kar|baat kar) (?:loon|lun|leta hoon|leti hoon)"
        r"|उस (?:वक्त|समय) मैं घर पर (?:रहूँगा|रहूँगी|रहूंगा|रहूंगी) तो (?:आराम से )?बात कर (?:पाएंगे|पाएँगे)"
        r"(?: (?:पर |और )?(?:मेरी उस )?(?:डाउट सॉल्विंग|फीस|रिफंड)(?: वाली बात)? का जवाब "
        r"(?:जरूर |ज़रूर )?तैयार रखिएगा(?: क्योंकि बिना उसके तो आगे (?:बढ़ना|बढ़ना) मुश्किल है)?)?"
    )
    return clauses[0] if re.fullmatch(plan, tail) else text


def _spoken_confirmation(answer: str, slot: datetime, offered: str) -> bool:
    """Accept only whole, affirmative clauses. A repeated hour must match the proposal."""
    normalized = _normal_time(answer)
    if re.search(r"[?？]", normalized) or _AMBIGUITY.search(normalized):
        return False
    if normalized.count("tomorrow") > 1 or ("tomorrow" in normalized and "tomorrow" not in _normal_time(offered)):
        return False
    weekday = _TOMORROW_WEEKDAY.search(normalized)
    if weekday:
        if _WEEKDAYS[weekday[1]] != slot.weekday():
            return False
        normalized = normalized[:weekday.start()] + "tomorrow" + normalized[weekday.end():]
    normalized = _strip_discussion(normalized)
    normalized = re.sub(r"[,!।.…\s]+", " ", normalized).strip()
    normalized = re.sub(r"\btomorrow\b\s*", "", normalized)
    # A spoken restatement can omit AM/PM only when it repeats the agreed hour.
    def check_clock(m):
        value, period = m.groups()
        value = _HOURS.get(value, value)
        h, _, mins = value.partition(":")
        if int(h) != (slot.hour % 12 or 12) or int(mins or '0') != slot.minute:
            return " OTHER "
        if period in ("am", "pm") and period != ("pm" if slot.hour >= 12 else "am"):
            return " OTHER "
        return " TIME "

    normalized = re.sub(r"(?<!\w)(" + _HOUR + r")\s*(am|pm|बजे|baje)(?!\w)", check_clock, normalized)
    # Discourse markers that refer back to the exact offered time. Do not
    # discard other times, alternatives or requests to do something first.
    normalized = re.sub(r"\s+(?:पर|pe|par)(?=\s+(?:call|phone|कॉल|फोन|कर|बात|baat))", " ", normalized)
    normalized = " ".join(normalized.split())
    if normalized.count("TIME") > 1:
        return False
    yes = r"(?:ठीक है|ठीक रहेगा|चलेगा|chalega|theek hai|thik hai|theek rahega|thik rahega|sahi hai|okay|ok|works for me|that works)"
    confirm = (r"(?:(?:आप|aap) )?(?:(?:फ़ोन|फोन|कॉल|call|phone) )?(?:कर (?:[लद]ीजि(?:ए|ये)(?:गा)?|लेना|देना)|"
               r"kar (?:(?:li|di)ji(?:ye|e)(?:ga)?|lena|dena)|करना|karna|kari(?:ye|e)(?:ga)?|करि(?:ए|ये)(?:गा)?)|"
               r"उस समय मैं (?:फ्री|खाली) (?:रहूँगा|रहूंगा|रहूँगी|रहूंगी)|बात करते हैं|बात कर सकते हैं|baat karte hain|baat kar sakte hain|"
               r"(?:please )?call (?:me|then)|speak then")
    # Permission is often spoken as a modal ("aap call kar sakte hain").
    # Require a phone verb, so permission to do something else cannot book a call.
    permission = (
        r"(?:(?:aap|आप) )?(?:call|phone|फ़?ोन|कॉल) "
        r"(?:kar sak(?:te|ti) (?:hain|hai|ho|hen)|kar (?:lein|len)|ki+ji(?:e|ye)(?:ga)?|"
        r"कर सकत[ेी] (?:हैं|है|हो)|कीजि(?:ए|ये)(?:गा)?|कर लें)"
    )
    # A statement about discussing the subject later, distinct from a
    # prerequisite ("first", "only if") or an unrelated follow-up request.
    availability = (
        r"(?:(?:tab |us waqt |us time |uss waqt )?(?:main |mai )|(?:main |mai )tab )(?:ghar (?:par |pe ))?"
        r"(?:free|available|khaali|khali) (?:rah(?:oo|u)?ng[ai]|hoon|hun)"
        r"|(?:तब |उस समय |उस वक्त )?मैं (?:घर पर )?(?:फ्री|खाली|उपलब्ध) (?:रहूँगा|रहूंगा|रहूँगी|रहूंगी|हूँ)"
    )
    later = (r"(?:तब |फिर |उस समय )?(?:मैं |हम )?"
             r"(?:(?:सारी |पूरी )?(?:डिटेल्स?|डिटेल|जानकारी) )?(?:समझ|देख|जान) "
             r"(?:लूँगा|लूंगा|लूँगी|लूंगी|लेंगे)(?: (?:सारी |पूरी )?(?:डिटेल्स?|डिटेल|जानकारी))?"
             r"|(?:तब |फिर )?(?:विस्तार से |आराम से )?बात (?:करेंगे|कर लेंगे|करते हैं)"
             r"|(?:tab |phir )?(?:detail mein |aaram se )?baat (?:karte hain|kar lenge|karenge)"
             r"|tab tak (?:main |hum )?(?:baaki |doosre |dusre )?(?:options|details|brochure|plans?) "
             r"(?:bhi )?(?:dekh|padh|check kar) (?:(?:leta|leti|lete) (?:hoon|hun|hain)|l(?:oo|u)ng[ai])")
    # "haan" by itself can be just a listening cue.
    # "Then" can refer to the offered slot only inside an affirmative
    # clause. Never discard a bare reference, condition or counteroffer.
    when = r"(?:तब|उसी समय|उस समय|उस वक्त|तभी|usi time|usi samay|us samay|uss? waqt|uss? time|tabhi|tab)"
    # A noun qualifies only an hour already checked by check_clock.
    slot_ref = r"TIME (?:का समय |का टाइम |ka time |ka samay |ka slot )?"
    # A convenience statement alone can describe the product. Require the
    # speaker to explicitly refer back to the call, even after "haan".
    convenient = (
        r"(?:su[bv]idha rahegi|suvidha hogi|convenient (?:hai|rahega)|सुविधा (?:रहेगी|होगी)) "
        rf"{when} (?:baat (?:karte hain|kar lenge|karenge)|बात (?:करते हैं|कर लेंगे|करेंगे))"
    )
    anchored = rf"(?:{slot_ref}|{when} )(?:baat kar lenge|baat karenge|बात कर लेंगे|बात करेंगे)"
    permission_at = rf"(?:(?:aap|आप) )?{slot_ref}(?:{permission}|{confirm})"
    main = rf"(?:(?:{slot_ref}|{when} )?(?:{yes}|{confirm}|{convenient}|{permission})|{anchored}|{permission_at})"
    return bool(re.fullmatch(
        rf"(?:(?:हाँ जी|हां जी|haan ji|han ji|हाँ|हां|जी|ha{{1,4}}n|ji|yes) )?{main}"
        rf"(?: {main}){{0,2}}(?: (?:{later}|{availability}))?(?: (?:thanks|thank you|bye|धन्यवाद|बाय))*", normalized
    ))


def needs_slot_check(offer: str, reply: str, now: datetime) -> bool:
    """After an unconfirmed callback, guide the rep without creating a booking."""
    try:
        if parse_slot(offer, now) <= now:
            return False
    except ValueError:
        return False
    if _TOMORROW_WEEKDAY.search(_normal_time(reply)):
        return True
    return bool(re.match(
        r"^(?:ha{1,4}n(?:ji)?\b|yes\b|ok(?:ay)?\b|theek\b|thik\b|हाँ|हां|ठीक|जी)",
        reply.strip(), re.I,
    ))


def parse_slot(text: str, anchor: datetime) -> datetime:
    """Require a day and an unambiguous clock. Never infer AM vs PM."""
    text = _normal_time(text)
    if _AMBIGUITY.search(text):
        raise ValueError("Give one definite callback time.")
    for word in ("कल", "நாளை", "రేపు", "ನಾಳೆ", "আগামীকাল", "उद्या", "કાલે", "നാളെ", "ਕੱਲ੍ਹ", "କାଲି", "kal"):
        text = re.sub(r"(?<!\S)" + word + r"(?=\s|$)", "tomorrow", text)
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
    weekday = _TOMORROW_WEEKDAY.search(text)
    if weekday and _WEEKDAYS[weekday[1]] != date.weekday():
        raise ValueError("The weekday and date disagree.")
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
    if explicit_native_acceptance(answer) or _spoken_confirmation(answer, slot, offer):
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
