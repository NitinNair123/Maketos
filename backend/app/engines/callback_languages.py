"""Conservative callback cues for the application's supported language modes.

These are deliberately narrow phrase matches, not a general intent classifier.
Unknown or ambiguous language passes through unchanged.
"""

import unicodedata
import re


# (callback phrases, positive acceptance phrases, negative/counteroffer phrases,
#  transition words, sales-topic words). Common English loanwords are shared.
_CUES = {
    "hinglish": (("call kar", "call karo", "call karu", "call karun", "phone kar", "wapas call", "baad mein baat", "kal baat"), ("theek hai", "thik hai", "sahi hai", "theek rahega", "sahi rahega", "haan chalega"), ("nahi chalega", "nahin chalega", "nahi hoga", "nahi kar", "mat kar", "nahi theek"), ("lekin", "magar", "par"), ("daam", "keemat", "fees", "kimat")),
    "hindi": (("वापस कॉल", "फिर कॉल", "बाद में कॉल", "कल कॉल", "बाद में फोन", "कल फोन", "फिर फोन", "बाद में बात", "कल बात"), ("ठीक है", "ठीक रहेगा", "चलेगा", "सही है", "मंजूर है"), ("नहीं चलेगा", "नहीं होगा", "मत करना", "मत करिए", "ठीक नहीं", "नहीं कर"), ("लेकिन", "मगर", "पर"), ("कीमत", "दाम", "शुल्क", "फीस", "मूल्य", "कार्यक्रम")),
    "tamil": (("மீண்டும் அழை", "திரும்ப அழை", "பிறகு அழை", "நாளை அழை", "பிறகு போன்", "நாளை போன்", "பிறகு பேச", "நாளை பேச"), ("சரி", "பரவாயில்லை", "சம்மதம்"), ("வேண்டாம்", "முடியாது", "சரியில்லை", "அழைக்காத"), ("ஆனால்", "ஆனா"), ("விலை", "கட்டணம்", "செலவு", "பாடத்திட்டம்")),
    "telugu": (("తిరిగి కాల్", "మళ్లీ కాల్", "తర్వాత కాల్", "రేపు కాల్", "తర్వాత ఫోన్", "రేపు ఫోన్", "తర్వాత మాట్లాడ", "రేపు మాట్లాడ"), ("సరే", "పర్వాలేదు", "ఒప్పుకుంటాను"), ("వద్దు", "కుదరదు", "వీలుకాదు", "చేయకండి"), ("కానీ", "అయితే"), ("ధర", "ఫీజు", "ఖర్చు", "కోర్సు")),
    "kannada": (("ಮತ್ತೆ ಕರೆ", "ನಂತರ ಕರೆ", "ನಾಳೆ ಕರೆ", "ಮರಳಿ ಕರೆ", "ನಂತರ ಫೋನ್", "ನಾಳೆ ಫೋನ್", "ನಾಳೆ ಮಾತಾಡ"), ("ಸರಿ", "ಪರವಾಗಿಲ್ಲ", "ಒಪ್ಪಿಗೆ"), ("ಬೇಡ", "ಆಗುವುದಿಲ್ಲ", "ಸಾಧ್ಯವಿಲ್ಲ", "ಕರೆ ಮಾಡಬೇಡಿ", "ಸರಿಯಲ್ಲ"), ("ಆದರೆ", "ಆದ್ರೇ"), ("ಬೆಲೆ", "ಶುಲ್ಕ", "ವೆಚ್ಚ", "ಕೋರ್ಸ್")),
    "bengali": (("আবার ফোন", "পরে ফোন", "কাল ফোন", "আবার কল", "পরে কল", "কাল কল", "পরে কথা", "কাল কথা"), ("ঠিক আছে", "চলবে", "সম্মত"), ("চলবে না", "হবে না", "ফোন করবেন না", "ঠিক নয়"), ("কিন্তু", "তবে"), ("দাম", "মূল্য", "খরচ", "ফি", "কোর্স")),
    "marathi": (("परत कॉल", "नंतर कॉल", "उद्या कॉल", "परत फोन", "नंतर फोन", "उद्या फोन", "उद्या बोल"), ("ठीक आहे", "चालेल", "मान्य आहे"), ("चालणार नाही", "शक्य नाही", "फोन करू नका", "ठीक नाही"), ("पण", "परंतु"), ("किंमत", "शुल्क", "खर्च", "फी", "अभ्यासक्रम")),
    "gujarati": (("પાછો ફોન", "ફરી ફોન", "પછી ફોન", "કાલે ફોન", "પછી કોલ", "કાલે કોલ", "પછી વાત", "કાલે વાત"), ("બરાબર", "ઠીક છે", "ચાલશે", "મંજૂર"), ("નહીં ચાલે", "નથી ચાલતું", "શક્ય નથી", "ફોન ન કરશો"), ("પણ", "પરંતુ"), ("કિંમત", "ફી", "ખર્ચ", "કોર્સ")),
    "malayalam": (("തിരിച്ചു വിളി", "വീണ്ടും വിളി", "പിന്നെ വിളി", "നാളെ വിളി", "പിന്നീട് വിളി", "പിന്നെ ഫോൺ", "നാളെ ഫോൺ", "നാളെ സംസാര"), ("ശരി", "കുഴപ്പമില്ല", "സമ്മതം"), ("വേണ്ട", "പറ്റില്ല", "സാധ്യമല്ല", "വിളിക്കരുത്", "ശരിയല്ല"), ("പക്ഷേ", "എന്നാൽ"), ("വില", "ഫീസ്", "ചെലവ്", "കോഴ്സ്")),
    "punjabi": (("ਵਾਪਸ ਫੋਨ", "ਫਿਰ ਫੋਨ", "ਬਾਅਦ ਵਿੱਚ ਫੋਨ", "ਕੱਲ੍ਹ ਫੋਨ", "ਵਾਪਸ ਕਾਲ", "ਕੱਲ੍ਹ ਕਾਲ", "ਬਾਅਦ ਵਿੱਚ ਗੱਲ", "ਕੱਲ੍ਹ ਗੱਲ"), ("ਠੀਕ ਹੈ", "ਚੱਲੇਗਾ", "ਮਨਜ਼ੂਰ ਹੈ"), ("ਨਹੀਂ ਚੱਲੇਗਾ", "ਨਹੀਂ ਹੋਵੇਗਾ", "ਫੋਨ ਨਾ ਕਰੋ", "ਠੀਕ ਨਹੀਂ"), ("ਪਰ", "ਲੇਕਿਨ"), ("ਕੀਮਤ", "ਦਾਮ", "ਫੀਸ", "ਖਰਚਾ", "ਕੋਰਸ")),
    "odia": (("ପୁଣି ଫୋନ", "ପରେ ଫୋନ", "କାଲି ଫୋନ", "ପୁଣି କଲ", "ପରେ କଲ", "କାଲି କଲ", "ପରେ କଥା", "କାଲି କଥା"), ("ଠିକ୍ ଅଛି", "ଠିକ ଅଛି", "ଚଳିବ", "ରାଜି"), ("ଚଳିବ ନାହିଁ", "ହେବ ନାହିଁ", "ଫୋନ କରନ୍ତୁ ନାହିଁ", "ଠିକ୍ ନୁହେଁ"), ("କିନ୍ତୁ", "ହେଲେ"), ("ଦାମ", "ମୂଲ୍ୟ", "ଖର୍ଚ୍ଚ", "ଫିସ", "ପାଠ୍ୟକ୍ରମ")),
}
_ENGLISH_SALES = ("price", "pricing", "fee", "cost", "discount", "product", "program", "course", "offer", "refund", "features", "company", "pitch")


def _normalized(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").casefold().replace("फ़ोन", "फोन")


def has_native_callback_offer(text: str, language: str) -> bool:
    cues = _CUES.get(language)
    normalized = _normalized(text)
    if language in ("hindi", "hinglish") and re.search(
        r"(?:कल|tomorrow|टुमॉरो|kal)[^.!?।]{0,42}(?:कॉल|फोन|call|phone)|"
        r"(?:कॉल|फोन|call|phone)[^.!?।]{0,36}(?:कल|tomorrow|टुमॉरो|kal)", normalized
    ):
        return True
    if not cues:
        return False
    for phrase in cues[0]:
        parts = _normalized(phrase).split()
        if _normalized(phrase) in normalized:
            return True
        # Natural speech often inserts a time between "tomorrow" and "call".
        if len(parts) >= 2 and re.search(
            re.escape(parts[0]) + r"[^.!?।]{0,45}" + re.escape(parts[-1]), normalized
        ):
            return True
    return False


def trim_native_callback_question(reply: str, language: str) -> str:
    cues = _CUES.get(language)
    if not cues:
        return reply
    source = unicodedata.normalize("NFC", reply or "")
    normalized = source.casefold()
    if len(normalized) != len(source):
        return reply
    _, accepted, rejected, transitions, sales = cues
    if any(_normalized(word) in normalized for word in rejected):
        return reply
    matches = [(normalized.find(_normalized(word)), len(_normalized(word))) for word in accepted if _normalized(word) in normalized]
    if not matches:
        return reply
    start, length = min(matches)
    acceptance_end = start + length
    boundaries = []
    for word in transitions:
        word = _normalized(word)
        for match in re.finditer(re.escape(word), normalized[acceptance_end:]):
            index = acceptance_end + match.start()
            end = index + len(word)
            if (index == 0 or normalized[index - 1].isspace() or normalized[index - 1] in ",;—-") and (
                end == len(normalized) or normalized[end].isspace() or normalized[end] in ",;—-"
            ):
                boundaries.append((index, len(word)))
    boundaries += [(i + 1, 0) for i, char in enumerate(normalized) if i >= acceptance_end and char in ".।"]
    for index, size in sorted((i, n) for i, n in boundaries if i >= 0):
        tail = re.split(r"[.!।]", normalized[index + size:], maxsplit=1)[0]
        if "?" in tail and any(_normalized(word) in tail for word in (*sales, *_ENGLISH_SALES)):
            prefix = source[:index].rstrip(" ,;—-।.")
            return prefix + "."
    return reply


def explicit_native_acceptance(answer: str) -> bool:
    """Only whole affirmative responses, never substrings of a counteroffer."""
    return any(_normalized(answer) in map(_normalized, cues[1]) for cues in _CUES.values())
