"""Conservative predictions for private, text-only voice drafts.

A fragment can start work but NEVER authorize playback. Validate the whole final
against a much narrower grammar. Only the final drives scoring and state.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import re
import unicodedata

from app.engines.followup import parse_slot


@dataclass(frozen=True)
class Forecast:
    kind: str
    request: str


def _words(text: str) -> str:
    text = unicodedata.normalize("NFC", text.casefold())
    return re.sub(r"\s+", " ", re.sub(r"[.,!।?？]", " ", text)).strip()


# Opening introductions have no effect on a permission-only answer. Don't
# generalize this to "have you enquired", requests for consent, or long calls.
_GREET = r"(?:hi|hello|हेलो|हैलो|नमस्ते|नमस्कार|good (?:morning|evening|afternoon))"
_INTRO = (rf"(?:{_GREET} )?(?:मैं |i am |this is )?[^0-9₹%]{{1,65}}?"
          r"(?:से (?:बोल|(?:कॉल|call|बात) कर) रह[ाी] (?:हूँ|हूं)|calling from [a-z ]{1,30}) ")
_TIME = r"(?:(?:a|one|two|1|2|एक|दो) (?:minutes?|मिनट|moment|second|सेकंड))"
_PERMISSION = re.compile(
    rf"(?:{_INTRO})?(?:(?:अभी |क्या |आप |आपके पास ){{0,3}}(?:{_TIME} )?"
    r"(?:(?:बात कर सकते|फ्री|खाली|free|समय|time) (?:है|हैं)(?: आप)?|मिलेंगे|मिलेगा)"
    rf"|(?:do you have|have you got|can i take) {_TIME}(?: to (?:chat|talk))?(?: now)?"
    r"|(?:can we talk|are you free to talk|is this a good time)(?: right)? now)"
)
_DISCOVERY = re.compile(
    r"(?:आपको |आप )?(?:किस (?:तरह की|चीज़? में|चीज़? की)|कैसी|क्या|कौन सी) "
    r"(?:सबसे (?:ज़्यादा|ज्यादा) )?(?:मदद|सहायता|सपोर्ट|support|help)"
    r"(?: चाहते हैं| चाहती हैं| चाहिए| की ज़रूरत है| की जरूरत है)"
    r"|what (?:kind of )?(?:support|help) (?:would you like|do you need)(?: most)?"
)
_TOPIC = re.compile(r"(.{1,55}?) (?:के लिए|में|के लिये|for) (.+)")
_PRICE = re.compile(
    r"(?P<term>(?:(?:पूरे |एक )?साल|full year|one year|annually|annual|yearly|महीने|monthly)"
    r"(?: की| का)?)? *(?:फीस|फ़ीस|fees?|cost|price|कीमत|दाम) (?:is )?₹? *"
    r"(?P<amount>\d{3,8})(?: (?:रुपये|रुपए|rupees))?(?: है)?(?: (?P<tail>.+))?"
)
_FIT = re.compile(
    r"(?:क्या )?(?:(?:ये|यह) )?(?:आपके लिए |आपको |आपके (?:बजट|budget) में )?"
    r"(?:(?:ये|यह) )?(?:ठीक (?:है|रहेगा|रहेगी)|(?:फिट|fit) (?:होगा|होता है|होती है))"
    r"|(?:is that (?:ok|okay)|does (?:it|that) (?:work for you|fit your budget))"
)
_NEGATIVE = re.compile(
    r"(?:^| )(?:no|never|not|but|only if|without|if|instead|or|don't|except|unless|actually|won't|"
    r"मत|नहीं|नही|परंतु|लेकिन|मगर|या|अगर|न|बजाय|शायद|बाद|पहले|बिना)(?: |$)"
)
_CALL = re.compile(
    r"(?:(?:अच्छा|तो|ओके|ठीक है|okay|ok) ){0,3}(?:क्या )?(?:मैं |can i |may i )?"
    r"(?:(?:call you(?: back)?|phone you|आपको) )?(?:कल|tomorrow|आज|today) "
    r"(?:सुबह|दोपहर|शाम|evening|morning|afternoon) (?:at )?(?:\d{1,2}(?::\d\d)?|[^\s]+)"
    r"(?: बजे)?(?: (?:फिर|दोबारा))?(?: (?:कॉल|फोन|फ़ोन|call|phone) करूँ)?"
)
_WINDOW = re.compile(
    r"(?P<lead>(?:(?:रुकिए|रुकिये|wait|एक सेकंड|1 second) )?(?:मेरी बात पूरी नहीं हुई |"
    r"मैं (?:clear|क्लियर) कर (?:दूँ|दूं) |let me clarify )?)"
    r"(?P<service>classes|कक्षाएँ|कक्षाएं|क्लासेस|क्लासेज़|sessions|meetings|delivery|support|सपोर्ट|सहायता|training) "
    r"(?:are |is )?(?:only|सिर्फ़?|केवल) (?:on )?(?P<days>weekends?|weekdays?|वीकेंड्स?|वीकडेज़|"
    r"(?:सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार)(?: और (?:सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार))?)"
    r"(?: (?:को|पे|पर))?(?: (?:होती|होते))?(?: है| हैं)?"
)


def _topic(topic: str) -> str:
    # Letter-by-letter acronyms, e.g. "सी ए" and "CA".
    letters = dict(zip("ए बी सी डी ई एफ जी एच आई जे के एल एम एन ओ पी क्यू आर एस टी यू वी डब्ल्यू एक्स वाई ज़ेड".split(),
                       "abcdefghijklmnopqrstuvwxyz"))
    words = topic.split()
    length = 0
    while length < len(words) and words[length] in letters:
        length += 1
    if length >= 2:
        words[:length] = ["".join(letters[x] for x in words[:length])]
    return " ".join(words).replace("प्रेप", "prep")


# A recognizer often revises the script of a borrowed word at finalization.
# The default path preserves the entire utterance. Only predict endings of
# common Hindi predicates. Later additions, amounts and negations must match.
_LOANWORDS = {
    "डाउट": "doubt", "डाउट्स": "doubts", "मेंटोर": "mentor", "मेंटर": "mentor",
    "प्लीज़": "please", "प्लीज": "please", "सॉरी": "sorry", "पेमेंट": "payment",
    "मैसेज": "message", "मेसेज": "message", "कॉल": "call", "फोन": "phone",
    "सपोर्ट": "support", "प्लान": "plan", "ट्रायल": "trial", "डेमो": "demo",
    "क्लास": "class", "टीचर": "teacher", "मैथ्स": "maths", "सिलेबस": "syllabus",
    "रिफंड": "refund", "प्राइस": "price", "ऑफर": "offer", "सर्विस": "service",
}
_PERIODS = {"एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पाँच": "5", "छह": "6"}
_ENDINGS = (
    # Start a private draft at the last substantive words of a question.
    # Only the exact completed thought on the final transcript can reuse it.
    (r"(?:सबसे )?(?:मुश्किल|कठिन|आसान|बेहतर) क्या", " लगता है"),
    (r"(?:पहले )?आपकी (?:परेशानी|बात|दिक्कत|समस्या)", " सुनते हैं"),
    (r"(?:आप |अभी )?किस (?:class|कक्षा|श्रेणी|टीम|शहर)", " में हैं"),
    (r"(?:मिलता|मिलती|रहता|रहती|आता|आती|होता|होती|लगता|लगती|सकता|सकती|देता|देती)", " है"),
    (r"(?:किस|कौन सी) (?:class|कक्षा|श्रेणी|टीम|शहर) में", " हैं"),
    (r"(?:सकते|चाहते|पूछते|सुनते|बताते|करते|देते|रहते|मिलते|होते|जाते)", " हैं"),
    (r"(?:ले|देख|बता|भेज)", " दीजिए"),
    (r"(?:अभी|अब) payment", " कर दीजिए"),
    (r"(?:मिनट|घंटे|दिन) में (?:जवाब|reply|response)", " मिलता है"),
)
_COMPLETE = re.compile(r" (?:मिलेगा|मिलेगी|करेंगे|दीजिए|सकेंगे|में हैं|पूछते हैं|सकती है|सकते हैं|मिलता है|मिलती है|करते हैं|सुनते हैं|देते हैं|चाहते हैं|रहता है|रहती है|लगता है|लगती है|होती है|होता है|आती है|आता है)$")


def _completion(words: str, final: bool) -> Forecast | None:
    tokens = words.split()
    if len(tokens) < 4 or any(mark in words for mark in ("₹", "बजे", "tomorrow", "कल ", "cowork")):
        return None
    for i, token in enumerate(tokens):
        tokens[i] = _LOANWORDS.get(token, token)
        if token in _PERIODS and i + 1 < len(tokens) and tokens[i+1] in ("घंटे", "मिनट", "दिन"):
            tokens[i] = _PERIODS[token]
    phrase = " ".join(tokens)
    # In a direct question a trailing आपको may arrive a beat after the
    # predicate. Limit this equivalence to a complete question about the
    # listener. Don't drop a qualifier, a subject, negation or a time.
    if re.search(r" क्या लगत[ाी] है आपको$", phrase):
        phrase = phrase.removesuffix(" आपको")
    if not final:
        for verb, ending in _ENDINGS:
            if re.search(" " + verb + "$", phrase):
                phrase += ending
                break
    return Forecast("completion", phrase) if _COMPLETE.search(phrase) else None


def forecast(text: str, *, final: bool) -> Forecast | None:
    if len(text) > 230 or any(c in text for c in "/%+-=;"):
        return None
    words = _words(text)
    if not final:
        # Start after enough letters to identify a weekday. Validate the entire
        # list on the final, including any extra days or exceptions.
        for day in ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"):
            prefix, _, last = words.rpartition(" ")
            if prefix.endswith(" और") and len(last) >= 3 and day.startswith(last):
                words = prefix + " " + day
                break
    window = _WINDOW.fullmatch(words)
    if window:
        days = {"वीकेंड्स": "weekends", "वीकेंड": "weekend",
                "वीकडेज़": "weekdays"}.get(window["days"], window["days"])
        service = "classes" if window["service"].startswith(("कक्षा", "क्लास")) else window["service"]
        return Forecast("restriction", f"{window['lead']}{service} सिर्फ {days} को हैं।")
    if not words or _NEGATIVE.search(words.replace("पहले आपकी ", "आपकी ")):
        return None
    if _PERMISSION.fullmatch(words) or (
        not final and re.match(_GREET + r" (?:मैं|i am|this is) ", words)
    ):
        return Forecast("permission", "नमस्ते, क्या अभी बात कर सकते हैं?")
    if not final and re.search(r"(?:अभी|क्या आप) (?:एक|दो|1|2) मिन", words):
        return Forecast("permission", "नमस्ते, क्या अभी बात कर सकते हैं?")

    # Keep the subject of discovery, including the product or exam, verbatim.
    parts = _TOPIC.fullmatch(words)
    subject, question = (_topic(parts[1]), parts[2]) if parts else ("", words)
    if _DISCOVERY.fullmatch(question) or (
        not final and re.match(r"(?:(?:आपको|आप) )?(?:किस (?:तरह|चीज)|what kind of (?:hel|supp))", question)
    ):
        prefix = subject + " के लिए " if subject else ""
        return Forecast("discovery", prefix + "आपको किस तरह की मदद चाहिए?")

    price = _PRICE.fullmatch(_words(re.sub(r"(?<=\d),(?=\d)", "", text)))
    if price and (not final or _FIT.fullmatch(price["tail"] or "")):
        term = price["term"] or ""
        return Forecast("price", f"{term} फीस ₹{price['amount']} है। क्या ये आपके लिए ठीक रहेगा?".strip())

    clock_text = text
    if not final:
        # Only a private draft can use this early script. A final in the
        # precise scheduling grammar must independently confirm the slot.
        words = re.sub(r"^(?:ओके )?कैन आई कॉल यू (?:बैक )?टु(?:मो|मा|मॉ)रो ", "can i call you back tomorrow ", words)
        words = words.replace(" इवनिंग ", " evening ").replace(" मॉर्निंग ", " morning ")
        words = re.sub(r" (?:ब|बज)$", " बजे", words)
        clock_text = words
    if not final and re.search(r"मैं आपको (?:कल|आज) (?:शाम|सुबह|दोपहर) [^ ]+ बजे", words):
        words = re.sub(r"( बजे).*", r"\1", words) + " फोन करूँ"
    if _CALL.fullmatch(words) and re.search(r"(?:call|phone|कॉल|फोन|फ़ोन)", words):
        try:
            slot = parse_slot(clock_text, datetime.now(timezone.utc))
        except ValueError:
            return None
        day = "tomorrow" if "tomorrow" in words or "कल" in words else "today"
        return Forecast("callback", f"Can I call you back {day} at {slot:%I:%M %p} IST?")
    return _completion(words, final)
