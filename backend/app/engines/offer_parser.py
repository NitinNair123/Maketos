"""Zero-Lag (<5ms) Synchronous Offer, Discount & Signal Parser.

Runs BEFORE the customer speaks on Turn N so price offers ("₹18,000", "18k", "18 hazaar",
"fifteen thousand", "pandrah hazaar", "20% off", "half price"), close attempts, and severe
disrespect immediately update the deterministic pricing & purchase gates on the CURRENT turn.
"""

import re
from dataclasses import dataclass


from typing import Literal


@dataclass
class SyncTurnSignals:
    offered_price: float | None = None
    offered_discount_pct: float | None = None
    asked_to_close: bool = False
    interrupted_customer: bool = False
    interruption_style: Literal["none", "polite", "neutral", "abrupt"] = "none"
    severe_disrespect_or_spam_push: bool = False
    polite_disqualification_exit: bool = False
    explicit_call_end_requested: bool = False
    admitted_time_wasting: bool = False
    off_topic_or_trolling: bool = False
    consecutive_repeat_count: int = 0
    prior_polite_exit_count: int = 0
    ignored_buyer_question: int = 0
    buyer_move: str = ""
    buyer_reaction: str = "neutral"
    reply_scope: str = ""
    final_farewell: bool = False


_POLITE_INTERRUPT_RE = re.compile(
    r"\b(?:sorry|excuse\s+me|pardon|my\s+bad|apologies|maaf|ek\s+second|one\s+second|"
    r"quick\s+point|just\s+to\s+clarify|good\s+point|fair\s+point|aapki\s+baat\s+sahi|"
    r"bilkul|totally\s+understand|i\s+hear\s+you|makes\s+sense)\b|माफ़? (?:करें|कीजिए)|एक सेकंड|ज़रा सुनिए",
    re.I,
)
_ABRUPT_INTERRUPT_RE = re.compile(
    r"\b(?:listen\s+to\s+me|no\s+no|forget\s+that|just\s+buy|sign\s+up\s+now|pay\s+now|"
    r"don'?t\s+worry\s+about|chhodo|bas\s+suno|suno\s+pehle|shut\s+up|you'?re\s+wrong|wrong)\b|बस सुनो|चुप रहो|पहले मेरी सुनो",
    re.I,
)


# Explicit discount percentages ONLY (never matches "80% of clients", "40% faster", "+ 18% GST")
_DISCOUNT_PCT_AFTER_RE = re.compile(
    r"\b(\d{1,2}(?:\.\d+)?)\s*(?:%|percent|per\s*cent)\s*"
    r"(?:off|discount|less|chhoot|kam|concession|rebate|waiver|reduction|markdown)\b",
    re.I,
)
_DISCOUNT_PCT_BEFORE_RE = re.compile(
    r"\b(?:discount|off|less|chhoot|concession|rebate|waiver|reduce|reduction|drop|slash)"
    r"(?:\s+of|\s+by)?\s+(\d{1,2}(?:\.\d+)?)\s*(?:%|percent|per\s*cent)\b",
    re.I,
)
_HALF_PRICE_RE = re.compile(
    r"\b(?:half\s+(?:the\s+)?price|half\s+rate|aadhe\s+daam|aadha\s+rate|aadhe\s+mein|50\s*-\s*50\s+price)\b",
    re.I,
)
_GST_AFTER_RE = re.compile(r"^\s*(?:\+|plus)\s*(\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s*(?:gst|tax)\b", re.I)

_K_RE = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d{1,4}(?:\.\d+)?)\s*k\b", re.I)
_HAZAAR_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*(?:hazaar|hazar|thousand|हज़?ार)\b", re.I)
_LAKH_RE = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*(?:lakh|lac|lakhs)\b", re.I)
_RUPEE_PREFIX_RE = re.compile(r"(?:₹|rs\.?|inr|rupees?)\s*(\d[\d,]{0,7}\d(?:\.\d+)?)", re.I)
_RUPEE_SUFFIX_RE = re.compile(
    r"(?<![\w.,])(\d[\d,]{0,7}\d(?:\.\d+)?)\s*(?:rupees?|rs\.?|inr|रुपये|रुपए|रुपयों|रूपीस|रुपीस)(?!\w)", re.I,
)
_OFFER_CONTEXT_NUM_RE = re.compile(
    r"\b(?:for|at|final|only|just|price|offer|give\s+you|kar\s+denge|de\s+denge|padega|lagayenge)\s+"
    r"(?:₹|rs\.?\s*)?([\d,]{3,9})\b",
    re.I,
)
_SUFFIX_OFFER_NUM_RE = re.compile(
    r"\b([\d,]{3,9})\s*(?:mein\s+(?:kar|de|le|ho|mil)|final\s+(?:hai|price|kar)|tak\s+(?:kar|ho)|padega|lagega|le\s+lo)\b",
    re.I,
)

# English & Hinglish spoken word-numbers for thousands/lakhs (e.g. "fifteen thousand", "pandrah hazaar")
_WORD_NUMS: dict[str, float] = {
    "one": 1, "ek": 1,
    "two": 2, "do": 2,
    "three": 3, "teen": 3,
    "four": 4, "chaar": 4, "char": 4,
    "five": 5, "paanch": 5, "panch": 5,
    "six": 6, "chhe": 6, "che": 6,
    "seven": 7, "saat": 7,
    "eight": 8, "aath": 8,
    "nine": 9, "nau": 9,
    "ten": 10, "das": 10,
    "eleven": 11, "gyarah": 11,
    "twelve": 12, "baarah": 12, "barah": 12,
    "thirteen": 13, "terah": 13,
    "fourteen": 14, "chaudah": 14, "chodah": 14,
    "fifteen": 15, "pandrah": 15, "pandra": 15,
    "sixteen": 16, "solah": 16, "sola": 16,
    "seventeen": 17, "satrah": 17, "satra": 17,
    "eighteen": 18, "atharah": 18, "attharah": 18, "athara": 18,
    "nineteen": 19, "unnees": 19, "unnis": 19,
    "twenty": 20, "bees": 20, "bis": 20,
    "twenty one": 21, "twenty-one": 21, "ikkees": 21,
    "twenty two": 22, "twenty-two": 22, "baais": 22, "bais": 22,
    "twenty three": 23, "twenty-three": 23, "teis": 23,
    "twenty four": 24, "twenty-four": 24, "chaubees": 24, "chobis": 24,
    "twenty five": 25, "twenty-five": 25, "pachchees": 25, "pachis": 25,
    "thirty": 30, "tees": 30,
    "thirty five": 35, "thirty-five": 35, "paintees": 35,
    "forty": 40, "chaalees": 40, "chalis": 40,
    "forty five": 45, "forty-five": 45, "paintalis": 45,
    "fifty": 50, "pachaas": 50, "pachas": 50,
    "sixty": 60, "saath": 60,
    "seventy": 70, "sattar": 70,
    "eighty": 80, "assi": 80,
    "ninety": 90, "nabbe": 90,
    "dedh": 1.5, "dhai": 2.5,
}
# Match compound tens before their trailing digit ("twenty seven thousand"
# must never be treated as seven thousand). Keep the same units for recall.
for _ten in ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"):
    for _one in ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine"):
        for _sep in (" ", "-"):
            _WORD_NUMS[_ten + _sep + _one] = _WORD_NUMS[_ten] + _WORD_NUMS[_one]

_HINDI_NUMBERS = """
शून्य एक दो तीन चार पाँच छह सात आठ नौ
दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस
तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस
चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास
पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ
साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर
सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी
नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे
""".split()
_WORD_NUMS.update({word: n for n, word in enumerate(_HINDI_NUMBERS)})
_WORD_NUMS.update({"पांच": 5, "सत्ताइस": 27, "sattais": 27, "pachees": 25})


def hindi_thousands(amount: int) -> str:
    if 1000 <= amount < 100000 and amount % 1000 == 0:
        return _HINDI_NUMBERS[amount // 1000] + " हज़ार"
    return ""


_WORD_KEY_PATTERN = "|".join(sorted((re.escape(k) for k in _WORD_NUMS), key=len, reverse=True))
_WORD_THOUSAND_RE = re.compile(
    rf"\b({_WORD_KEY_PATTERN})\s+(?:thousand|hazaar|hazar|हज़?ार)\b(?:\s+(?:five\s+hundred|paanch\s+sau))?",
    re.I,
)
_WORD_LAKH_RE = re.compile(rf"\b({_WORD_KEY_PATTERN})\s+(?:lakh|lac|lakhs)\b", re.I)

_CLOSE_WORDS_RE = re.compile(
    r"\b(?:shall\s+we\s+proceed|send\s+(?:you\s+)?(?:the\s+)?(?:payment|enrollment|onboarding)?\s*link|"
    r"sent\s+(?:you\s+)?(?:the\s+)?(?:payment|enrollment|onboarding)?\s*link|"
    r"enroll\s+today|ready\s+to\s+enroll|book\s+(?:your\s+seat|the\s+batch)|"
    r"close\s+this|lock\s+(?:this|it)\s+in|done\s+karein|payment\s+kar|"
    r"upi\s+link|confirm\s+your\s+order|sign\s+you\s+up|get\s+you\s+started|"
    r"register\s+today|link\s+bhej|shuru\s+karein|finalize\s+today)\b",
    re.I,
)
_NEGATED_CLOSE_RE = re.compile(
    r"\b(?:don't\s+have\s+to\s+(?:pay|enroll|book|sign)|no\s+pressure\s+to\s+(?:pay|enroll|buy)|"
    r"before\s+we\s+(?:proceed|enroll|close|lock))\b",
    re.I,
)
_RUDE_RE = re.compile(
    r"\b(?:stupid|idiot|fool|moron|loser|waste\s+my\s+time|shut\s+up|bewakoof|pagal|gadha|bakwas|bakwaas|"
    r"don't\s+be\s+cheap|you\s+can't\s+afford|bullshit|fuck|chutiya|"
    r"get\s+lost|buzz\s+off|piss\s+off|screw\s+off|f\*?\s*off|go\s+to\s+hell|"
    r"nikal|dafa\s+ho|bhaad\s+mein)\b",
    re.I,
)
_EXPLICIT_CALL_END_RE = re.compile(
    r"(?:^|\b)(?:hang\s+up|cut\s+the\s+call|call\s+cut|call\s+rakh|kall\s+rakh|"
    r"phone\s+rakh|call\s+kaat|disconnect(?:\s+the\s+call)?|end\s+the\s+call|"
    r"phir\s+rakho\s+na|rakho\s+na|rakh\s+do|kat\s+do|band\s+karo\s+call|band\s+kar)(?:\b|$)",
    re.I,
)
_STANDALONE_CALL_END_RE = re.compile(r"^(?:cut|kaat|kat|rakh|rakho|band)(?:\s+(?:kar|karo|de|do|na|it|call|phone))?$", re.I)
_TIME_WASTING_RE = re.compile(
    r"\b(?:time\s+waste\s+karne|timme\s+waste|timepass\s+karne|bas\s+timepass)\b",
    re.I,
)
_OFF_TOPIC_TROLL_RE = re.compile(
    r"\b(?:tu\s+ai\s+hai|you\s+are\s+an\s+ai|are\s+you\s+a\s+bot|open\s+source|nuke|"
    r"rasta\s+bata|rasta\s+btau|joke\s+suna)\b",
    re.I,
)
_PUSHY_PRESSURE_RE = re.compile(
    r"\b(?:buy\s+(?:this\s+)?right\s+now|pay\s+(?:₹|rs\.?\s*)?\d|just\s+pay|or\s+regret|"
    r"offer\s+expires|abhi\s+payment|stop\s+making\s+excuses|don't\s+miss\s+out|sign\s+now)\b",
    re.I,
)
_POLITE_EXIT_RE = re.compile(
    r"\b(?:not\s+(?:be\s+)?(?:the\s+right|a\s+good)\s+fit|stay\s+with\s+your\s+current|all\s+the\s+best\s+with|"
    r"wouldn't\s+want\s+to\s+waste\s+your|no\s+need\s+to\s+switch|wish\s+you\s+(?:all\s+the\s+)?(?:best|success)|"
    r"won't\s+push\s+you|completely\s+understand\s+if\s+you\s+stay)\b",
    re.I,
)

_DISCOUNT_BEFORE_RE = re.compile(
    r"(?:discount(?:\s+of)?|off(?:\s+of)?|save|saves|saving(?:\s+of)?|less(?:\s+of)?|reduce(?:\s+by)?|"
    r"deduct(?:ion)?(?:\s+of)?|rebate(?:\s+of)?|chhoot(?:\s+of)?)\s*(?:₹|rs\.?|inr)?\s*$",
    re.I,
)
_DISCOUNT_AFTER_RE = re.compile(
    r"^\s*(?:off|discount|less|chhoot|kam|discount\s+mil|rupees?\s+off)\b",
    re.I,
)
_FINAL_PRICE_BEFORE_RE = re.compile(
    r"(?:cost(?:\s+you)?|comes?\s+to|down\s+to|final(?:\s+price)?(?:\s+is|\s+will\s+be)?|"
    r"ours\s+is|our\s+(?:price|fee|plan|cost|package)\s+(?:is|starts\s+at)?|"
    r"we\s+(?:charge|offer|can\s+do)|i\s+can\s+(?:offer|give\s+(?:it\s+to\s+you\s+)?for|do)|"
    r"will\s+be|only|just|for|at|padega|de\s+denge|kar\s+denge|lagayenge)\s*(?:₹|rs\.?|inr)?\s*$",
    re.I,
)
_EXPLICIT_TOTAL_AFTER_RE = re.compile(r"^\s*(?:total|only|final|all\s*-?\s*in|for\s+the\s+(?:whole|full))\b", re.I)
_EMI_AFTER_RE = re.compile(r"^\s*(?:/\s*(?:mo|month)|per\s+month|monthly|mahine|emi)\b", re.I)
_NON_PRICE_UNIT_AFTER_RE = re.compile(
    r"^\s*(?:active\s+|happy\s+|total\s+|live\s+|paying\s+|enrolled\s+|verified\s+)?"
    r"(?:students?|learners?|users?|clients?|customers?|subscribers?|views?|followers?|"
    r"seats?|batch(?:es)?|months?|days?|hours?|weeks?|years?|people|kids|bacche|ranks?|"
    r"videos?|quality|resolution|schools?|companies|businesses|employees|teams?|projects?|reviews?|members?)\b",
    re.I,
)
_REFUSAL_BEFORE_RE = re.compile(
    r"(?:cannot|can't|cant|won't|wont|unable\s+to|not\s+possible\s+to|never|not\s+going\s+down\s+to)"
    r"\s+(?:do|go\s+down\s+to|offer|give(?:\s+it\s+for)?|drop\s+to|match|accept)\s*(?:₹|rs\.?|inr)?\s*$",
    re.I,
)
_BUDGET_QUESTION_BEFORE_RE = re.compile(
    r"(?:your\s+(?:real\s+|max(?:imum)?\s+|actual\s+)?budget(?:\s+(?:is|around|above|below|under|over|near))?|"
    r"is\s+your\s+budget(?:\s+(?:above|below|over|under|around))?|"
    r"aapka\s+budget(?:\s+kya)?|you\s+(?:mentioned|said|were\s+looking\s+(?:for|at|around))|"
    r"looking\s+around|budget\s+(?:above|below|over|under|cap\s+of))\s*(?:₹|rs\.?|inr)?\s*$",
    re.I,
)
_BUDGET_QUESTION_AFTER_RE = re.compile(r"^\s*(?:is\s+your\s+budget|your\s+budget|ka\s+budget)\b", re.I)
_COMPARISON_ANCHOR_AFTER_RE = re.compile(
    r"^\s*(?:aur|and|vs\.?|versus|se)\s*(?:₹|rs\.?|inr)?\s*[\d,]{3,9}(?:\s*k|\s*hazaar)?\s*"
    r"(?:ke\s+beech|mein\s+(?:sirf|bas|only)|ka\s+(?:farq|difference|gap))\b",
    re.I,
)
_COMPARISON_BETWEEN_BEFORE_RE = re.compile(
    r"(?:difference\s+between|gap\s+between|between)\s*(?:₹|rs\.?|inr)?\s*$",
    re.I,
)
_NEGATIVE_PREFIX_RE = re.compile(r"(?:^|[\s(])-\s*(?:₹|rs\.?|inr)?\s*$", re.I)
_GENERIC_COMPETITOR_RE = re.compile(
    r"\b(?:pw|physics\s*wallah|allen|fiitjee|byju|unacademy|zoho|salesforce|freshworks|tally|sap|"
    r"competitor|other\s+(?:vendor|provider|platform|option|institute)|elsewhere|unka|compared\s+to|whereas)\b",
    re.I,
)
_OUR_PRICE_MARKER_RE = re.compile(
    r"\b(?:ours\s+is|our\s+(?:price|fee|plan|cost|package|solution)\s+is|"
    r"we\s+(?:charge|offer|can\s+do)|i\s+can\s+(?:offer|give|do)|hamara)\b",
    re.I,
)


def _is_competitor_clause(clause_before: str, competitor_re: re.Pattern[str]) -> bool:
    """Return True if the current clause attributes this price to a competitor rather than our offer."""
    comp_matches = list(competitor_re.finditer(clause_before))
    if not comp_matches:
        return False
    last_comp_end = comp_matches[-1].end()
    tail_after_comp = clause_before[last_comp_end:]
    # If rep pivoted to "ours is / I can offer / we charge" AFTER naming the competitor, it's OUR offer.
    if _OUR_PRICE_MARKER_RE.search(tail_after_comp):
        return False
    return True


def _build_competitor_pattern(competitor_names: list[str] | None) -> re.Pattern[str]:
    if not competitor_names:
        return _GENERIC_COMPETITOR_RE
    extras: list[str] = []
    for name in competitor_names:
        cleaned = name.strip()
        if not cleaned:
            continue
        extras.append(re.escape(cleaned))
        # Also include distinctive first word (e.g. "Zoho" from "Zoho Basic", "Allen" from "Allen Digital")
        first_tok = cleaned.split()[0]
        if len(first_tok) >= 4 and first_tok.lower() not in {"local", "other", "cheaper", "market", "online", "offline"}:
            extras.append(re.escape(first_tok))
    if not extras:
        return _GENERIC_COMPETITOR_RE
    return re.compile(_GENERIC_COMPETITOR_RE.pattern + "|" + r"\b(?:" + "|".join(extras) + r")\b", re.I)


def _classify_amount(
    text: str,
    start: int,
    end: int,
    val: float,
    selling_price: float,
    competitor_re: re.Pattern[str],
) -> tuple[str, float] | None:
    """Distinguish a discount delta ('discount of 5k', '5k off') from an explicit final price ('cost you 20k')."""
    before = text[max(0, start - 52) : start]
    after = text[end : min(len(text), end + 36)]

    # Reject negative numbers (e.g. "-₹5000 cashback")
    if _NEGATIVE_PREFIX_RE.search(before):
        return None

    # Ignore monthly EMI amounts ("₹2,200 per month") and counts ("4,000 students", "20k active learners", "4k video")
    if _EMI_AFTER_RE.search(after) or _NON_PRICE_UNIT_AFTER_RE.search(after):
        return None

    # Ignore explicit refusals ("we cannot do ₹15,000"), budget echo questions ("Is your budget above ₹22,000?"),
    # and price-gap comparisons ("₹19,500 aur ₹25,000 ke beech sirf ₹450/month ka farq hai")
    if (
        _REFUSAL_BEFORE_RE.search(before)
        or _BUDGET_QUESTION_BEFORE_RE.search(before)
        or _BUDGET_QUESTION_AFTER_RE.search(after)
        or _COMPARISON_ANCHOR_AFTER_RE.search(after)
        or (_COMPARISON_BETWEEN_BEFORE_RE.search(before) and val < selling_price * 0.95)
    ):
        return None

    # Check clause-level competitor attribution (slice after last strong clause separator)
    clause_before = re.split(r"[.;!?\n]|,\s*(?:whereas|while|but|however)\b", before, flags=re.I)[-1]
    if _is_competitor_clause(clause_before, competitor_re):
        return None

    # Apply explicit "+ N% GST" surcharge when attached directly to a price ("₹25,000 + 18% GST" -> ₹29,500)
    gst_match = _GST_AFTER_RE.search(after)
    if gst_match:
        gst_pct = float(gst_match.group(1))
        if 1.0 <= gst_pct <= 40.0:
            val = round(val * (1.0 + gst_pct / 100.0), 2)

    # Discount delta ("discount of 5k", "5k off", "saves ₹5,000", "₹22,000 off") -> subtract from list price
    if _DISCOUNT_BEFORE_RE.search(before) or _DISCOUNT_AFTER_RE.search(after):
        if 0 < val < selling_price * 0.96:
            return ("discount_delta", round(selling_price - val, 2))
        return None

    if _FINAL_PRICE_BEFORE_RE.search(before) or _EXPLICIT_TOTAL_AFTER_RE.search(after):
        return ("explicit_final", val)

    return ("plain", val)


def _deduplicate_spans(raw_matches: list[tuple[int, int, float]]) -> list[tuple[int, int, float]]:
    """Keep one match per overlapping character span (preferring wider/more specific spans)."""
    ordered = sorted(raw_matches, key=lambda item: (item[0], -(item[1] - item[0])))
    deduped: list[tuple[int, int, float]] = []
    for start, end, val in ordered:
        if deduped and start < deduped[-1][1]:
            continue
        deduped.append((start, end, val))
    return deduped


def mentioned_amounts(text: str) -> list[tuple[int, int, float]]:
    """Literal candidate amounts, before discounts, GST or private price logic."""
    raw_matches: list[tuple[int, int, float]] = []
    for m in _K_RE.finditer(text):
        raw_matches.append((m.start(), m.end(), float(m.group(1)) * 1000.0))
    for m in _HAZAAR_RE.finditer(text):
        raw_matches.append((m.start(), m.end(), float(m.group(1)) * 1000.0))
    for m in _LAKH_RE.finditer(text):
        raw_matches.append((m.start(), m.end(), float(m.group(1)) * 100_000.0))
    for m in _RUPEE_SUFFIX_RE.finditer(text):
        raw_matches.append((m.start(), m.end(), float(m.group(1).replace(",", ""))))
    for m in _RUPEE_PREFIX_RE.finditer(text):
        raw_matches.append((m.start(), m.end(), float(m.group(1).replace(",", ""))))
    for m in _OFFER_CONTEXT_NUM_RE.finditer(text):
        raw_matches.append((m.start(1), m.end(1), float(m.group(1).replace(",", ""))))
    for m in _SUFFIX_OFFER_NUM_RE.finditer(text):
        raw_matches.append((m.start(1), m.end(1), float(m.group(1).replace(",", ""))))
    for m in _WORD_THOUSAND_RE.finditer(text):
        base = _WORD_NUMS.get(m.group(1).lower())
        if base is not None:
            extra = 500.0 if ("five hundred" in m.group(0).lower() or "paanch sau" in m.group(0).lower()) else 0.0
            raw_matches.append((m.start(), m.end(), base * 1000.0 + extra))
    for m in _WORD_LAKH_RE.finditer(text):
        base = _WORD_NUMS.get(m.group(1).lower())
        if base is not None:
            raw_matches.append((m.start(), m.end(), base * 100_000.0))

    return _deduplicate_spans(raw_matches)


def parse_sync_turn_signals(
    rep_transcript: str,
    product_selling_price: float,
    interrupted_customer: bool = False,
    competitor_names: list[str] | None = None,
) -> SyncTurnSignals:
    text = rep_transcript.strip().replace("’", "'")
    signals = SyncTurnSignals(interrupted_customer=interrupted_customer)
    if not text:
        return signals

    competitor_re = _build_competitor_pattern(competitor_names)
    explicit_finals: list[float] = []
    discount_offers: list[float] = []
    plain_offers: list[float] = []

    # 1. Explicit percentage discounts ONLY (never non-discount percentages like "80% of clients" or "18% GST")
    for pattern in (_DISCOUNT_PCT_AFTER_RE, _DISCOUNT_PCT_BEFORE_RE):
        for m in pattern.finditer(text):
            pct = float(m.group(1))
            if 1.0 <= pct <= 95.0:
                signals.offered_discount_pct = pct
                discount_offers.append(round(product_selling_price * (1.0 - pct / 100.0), 2))

    # 1b. "Half price" / "aadhe daam"
    if _HALF_PRICE_RE.search(text):
        signals.offered_discount_pct = 50.0
        discount_offers.append(round(product_selling_price * 0.5, 2))

    # 2. Collect all currency/number mentions with exact spans (deduplicated)
    for start, end, val in mentioned_amounts(text):
        classified = _classify_amount(text, start, end, val, product_selling_price, competitor_re)
        if classified is None:
            continue
        kind, effective_val = classified
        if kind == "explicit_final":
            explicit_finals.append(effective_val)
        elif kind == "discount_delta":
            discount_offers.append(effective_val)
        else:
            plain_offers.append(effective_val)

    # Filter realistic price offers relative to product_selling_price.
    # Explicit finals & discount deltas allow extreme slashes down to 4% of list (so huge slashes still get caught!).
    max_bound = product_selling_price * 1.35
    is_emi_only = bool(re.search(r"\b(?:per\s+month|/month|/mo|emi|monthly|mahine)\b", text, re.I))
    plain_min_bound = product_selling_price * (0.28 if is_emi_only else 0.15)
    explicit_min_bound = product_selling_price * 0.04

    valid_finals = [v for v in explicit_finals if explicit_min_bound <= v <= max_bound]
    valid_discounts = [v for v in discount_offers if explicit_min_bound <= v <= max_bound]
    valid_plain = [v for v in plain_offers if plain_min_bound <= v <= max_bound]

    if valid_finals:
        signals.offered_price = min(valid_finals)
    elif valid_discounts:
        signals.offered_price = min(valid_discounts)
    elif valid_plain:
        signals.offered_price = min(valid_plain)

    # Close, disrespect & polite-disqualification signals
    has_close_word = bool(_CLOSE_WORDS_RE.search(text))
    signals.asked_to_close = has_close_word and not bool(_NEGATED_CLOSE_RE.search(text))
    signals.severe_disrespect_or_spam_push = bool(_RUDE_RE.search(text))
    cleaned_cmd = re.sub(r"[^\w\s]", "", text).strip()
    signals.explicit_call_end_requested = bool(_EXPLICIT_CALL_END_RE.search(text)) or (
        len(cleaned_cmd.split()) <= 2 and bool(_STANDALONE_CALL_END_RE.match(cleaned_cmd))
    )
    signals.final_farewell = bool(re.search(
        r"(?:^|[.!।,]\s*)(?:(?:okay|thanks|thank you)[, ]+)?(?:goodbye|bye(?: bye)?|अलविदा|फिर मिलेंगे|சரி, வணக்கம்)[.!। ]*$",
        text, re.I,
    )) and not (signals.severe_disrespect_or_spam_push or signals.asked_to_close)
    signals.admitted_time_wasting = bool(_TIME_WASTING_RE.search(text))
    signals.off_topic_or_trolling = bool(_OFF_TOPIC_TROLL_RE.search(text))

    # Block sarcastic/pushy polite-exit exploits (e.g. "buy right now—no need to switch your brain off, pay ₹25,000!")
    has_pushy_pressure = bool(_PUSHY_PRESSURE_RE.search(text))
    signals.polite_disqualification_exit = (
        bool(_POLITE_EXIT_RE.search(text))
        and not signals.asked_to_close
        and not signals.severe_disrespect_or_spam_push
        and not has_pushy_pressure
        and signals.offered_price is None
    )

    if signals.interrupted_customer:
        if signals.severe_disrespect_or_spam_push or signals.asked_to_close or _ABRUPT_INTERRUPT_RE.search(text):
            signals.interruption_style = "abrupt"
        elif _POLITE_INTERRUPT_RE.search(text):
            signals.interruption_style = "polite"
        else:
            signals.interruption_style = "neutral"
    else:
        signals.interruption_style = "none"

    return signals
