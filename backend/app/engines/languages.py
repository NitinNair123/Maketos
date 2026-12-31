"""Single source of truth for the 11 supported Indian languages + Hinglish."""

from dataclasses import dataclass
from typing import Literal

LanguageKey = Literal[
    "hinglish",
    "english",
    "hindi",
    "tamil",
    "telugu",
    "kannada",
    "bengali",
    "marathi",
    "gujarati",
    "malayalam",
    "punjabi",
    "odia",
]

LANGUAGE_KEYS: tuple[str, ...] = (
    "hinglish",
    "english",
    "hindi",
    "tamil",
    "telugu",
    "kannada",
    "bengali",
    "marathi",
    "gujarati",
    "malayalam",
    "punjabi",
    "odia",
)


@dataclass(frozen=True)
class LanguageSpec:
    code: str
    label: str
    native_label: str
    bcp47: str
    stt_mode: Literal["codemix", "transcribe"]
    prompt_directive: str
    city_affinity: tuple[str, ...]
    featured: bool = False


SUPPORTED_LANGUAGES: dict[str, LanguageSpec] = {
    "hinglish": LanguageSpec(
        code="hinglish",
        label="Hinglish",
        native_label="Hinglish",
        bcp47="hi-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak casual, natural urban Indian Hinglish in Roman script (mixing everyday spoken Hindi and English naturally, "
            "the way an actual Indian caller talks on the phone — never formal textbook Hindi or corporate-speak)."
        ),
        city_affinity=("Delhi NCR", "Jaipur", "Lucknow", "Mumbai", "Pune"),
        featured=True,
    ),
    "english": LanguageSpec(
        code="english",
        label="English (India)",
        native_label="English",
        bcp47="en-IN",
        stt_mode="transcribe",
        prompt_directive=(
            "Speak ONLY casual, natural Indian English on a real phone call (contractions, everyday phrasing, never stiff or scripted). "
            "STRICT LANGUAGE RULE: Do NOT use any Hindi or Hinglish words (never say 'haan', 'bhai', 'bhaiya', 'dekhiye', 'arre', 'theek hai', 'kya', 'nahi', 'chaliye', 'bataiye')."
        ),
        city_affinity=("Bengaluru", "Mumbai", "Hyderabad", "Chennai", "Delhi NCR"),
        featured=True,
    ),
    "hindi": LanguageSpec(
        code="hindi",
        label="Hindi",
        native_label="हिन्दी",
        bcp47="hi-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural, everyday conversational Hindi (Devanagari script or clean spoken Hindi), mixing common English business terms "
            "like 'price', 'discount', 'demo', 'support', 'EMI' naturally as an Indian buyer speaks on the phone. Never sound like textbook Hindi."
        ),
        city_affinity=("Jaipur", "Lucknow", "Delhi NCR", "Indore", "Bhopal"),
        featured=True,
    ),
    "tamil": LanguageSpec(
        code="tamil",
        label="Tamil",
        native_label="தமிழ்",
        bcp47="ta-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Tamil (Tanglish phone-call style in Tamil script or easy spoken mix), blending everyday English business words "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Tamil Nadu, never stiff literary Tamil."
        ),
        city_affinity=("Chennai", "Coimbatore", "Madurai"),
    ),
    "telugu": LanguageSpec(
        code="telugu",
        label="Telugu",
        native_label="తెలుగు",
        bcp47="te-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Telugu (Tenglish phone-call style), mixing common English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Hyderabad or Andhra/Telangana."
        ),
        city_affinity=("Hyderabad", "Visakhapatnam", "Vijayawada"),
    ),
    "kannada": LanguageSpec(
        code="kannada",
        label="Kannada",
        native_label="ಕನ್ನಡ",
        bcp47="kn-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Kannada (Kanglish phone-call style), blending everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Bengaluru or Mysuru."
        ),
        city_affinity=("Bengaluru", "Mysuru"),
    ),
    "bengali": LanguageSpec(
        code="bengali",
        label="Bengali",
        native_label="বাংলা",
        bcp47="bn-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Bengali on a phone call, mixing everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Never sound overly formal or literary."
        ),
        city_affinity=("Kolkata", "Howrah"),
    ),
    "marathi": LanguageSpec(
        code="marathi",
        label="Marathi",
        native_label="मराठी",
        bcp47="mr-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Marathi on a phone call, mixing everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Pune or Mumbai."
        ),
        city_affinity=("Pune", "Mumbai", "Nagpur"),
    ),
    "gujarati": LanguageSpec(
        code="gujarati",
        label="Gujarati",
        native_label="ગુજરાતી",
        bcp47="gu-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Gujarati on a phone call, mixing everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real business-savvy caller from Ahmedabad or Surat."
        ),
        city_affinity=("Ahmedabad", "Surat", "Vadodara"),
    ),
    "malayalam": LanguageSpec(
        code="malayalam",
        label="Malayalam",
        native_label="മലയാളം",
        bcp47="ml-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Malayalam (Manglish phone-call style), mixing everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Kochi or Thiruvananthapuram."
        ),
        city_affinity=("Kochi", "Thiruvananthapuram"),
    ),
    "punjabi": LanguageSpec(
        code="punjabi",
        label="Punjabi",
        native_label="ਪੰਜਾਬੀ",
        bcp47="pa-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Punjabi on a phone call, mixing everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Chandigarh or Ludhiana."
        ),
        city_affinity=("Chandigarh", "Ludhiana", "Delhi NCR"),
    ),
    "odia": LanguageSpec(
        code="odia",
        label="Odia",
        native_label="ଓଡ଼ିଆ",
        bcp47="od-IN",
        stt_mode="codemix",
        prompt_directive=(
            "Speak natural conversational Odia on a phone call (Odia script or easy spoken mix), mixing everyday English business terms "
            "like 'price', 'discount', 'demo', 'EMI', 'support' naturally. Sound like a real caller from Bhubaneswar or Cuttack."
        ),
        city_affinity=("Bhubaneswar", "Cuttack"),
    ),
}

_BCP47_TO_SPEC: dict[str, LanguageSpec] = {
    spec.bcp47.lower(): spec
    for code, spec in SUPPORTED_LANGUAGES.items()
    if code != "hinglish"
}


def get_language_spec(key: str | None) -> LanguageSpec:
    """Resolve either an internal language key (e.g., 'tamil') or a BCP-47 code (e.g., 'ta-IN')."""
    if not key:
        return SUPPORTED_LANGUAGES["hinglish"]
    cleaned = key.strip().lower()
    if cleaned in SUPPORTED_LANGUAGES:
        return SUPPORTED_LANGUAGES[cleaned]
    if cleaned in _BCP47_TO_SPEC:
        return _BCP47_TO_SPEC[cleaned]
    return SUPPORTED_LANGUAGES["hinglish"]


def get_opening_greeting(
    language_style: str,
    first_name: str,
    gender: str,
    call_type: str = "warm_inbound",
) -> str:
    """Natural, native opening greeting for Call #1 across all 12 supported modes."""
    lang = (language_style or "hinglish").strip().lower()
    is_male = gender == "male"
    if (call_type or "warm_inbound").strip().lower() == "cold_call":
        if lang == "hinglish":
            return (
                "Hello? Haan, kaun bol raha hai?"
                if is_male
                else "Hello... ji, kahan se bol rahe hain?"
            )
        if lang == "hindi":
            return (
                "हैलो? हाँ, कौन बोल रहा है?"
                if is_male
                else "हैलो... जी, कहाँ से बोल रहे हैं?"
            )
        if lang == "tamil":
            return "ஹலோ? யாரு பேசுறீங்க?"
        if lang == "telugu":
            return "హలో? ఎవరు మాట్లాడుతున్నారు?"
        if lang == "kannada":
            return "ಹಲೋ? ಯಾರು ಮಾತಾಡ್ತಿರೋದು?"
        if lang == "bengali":
            return "হ্যালো? কে বলছেন?"
        if lang == "marathi":
            return "हॅलो? कोण बोलतंय?"
        if lang == "gujarati":
            return "હેલો? કોણ બોલો છો?"
        if lang == "malayalam":
            return "ഹലോ? ആരാണ് സംസാരിക്കുന്നത്?"
        if lang == "punjabi":
            return "ਹੈਲੋ? ਕੌਣ ਬੋਲ ਰਹੇ ਹੋ ਜੀ?"
        if lang == "odia":
            return "ହ୍ୟାଲୋ? କିଏ କହୁଛନ୍ତି?"
        return "Hello? Who's this?"

    # The caller may be unknown, but the enquiry is real.
    warm = {
        "english": f"Hi, {first_name} here. Is this about my enquiry?",
        "hinglish": f"Haan ji, {first_name} here. Maine details maangi thi, usi ke liye call hai?",
        "hindi": f"नमस्ते, मैं {first_name}। मैंने जानकारी माँगी थी, उसी बारे में कॉल है?",
        "tamil": f"ஹலோ, {first_name} பேசுறேன். நான் விவரம் கேட்டிருந்தேனே, அதுக்காகவா?",
        "telugu": f"హలో, నేను {first_name}. నేను వివరాలు అడిగాను కదా, దాని గురించేనా?",
        "kannada": f"ಹಲೋ, ನಾನು {first_name}. ನಾನು ವಿವರ ಕೇಳಿದ್ದೆ, ಅದರ ಬಗ್ಗೇನಾ?",
        "bengali": f"হ্যালো, {first_name} বলছি। আমি যে তথ্য চেয়েছিলাম, সেই ব্যাপারে?",
        "marathi": f"हॅलो, मी {first_name}. मी माहिती विचारली होती, त्यासाठी फोन केलाय का?",
        "gujarati": f"હેલો, હું {first_name}. મેં માહિતી માંગી હતી, એના માટે ફોન કર્યો છે?",
        "malayalam": f"ഹലോ, {first_name} ആണ്. ഞാൻ വിവരങ്ങൾ ചോദിച്ചിരുന്നു, അതിനെക്കുറിച്ചാണോ?",
        "punjabi": f"ਹੈਲੋ, ਮੈਂ {first_name}। ਮੈਂ ਜਾਣਕਾਰੀ ਮੰਗੀ ਸੀ, ਉਸੇ ਬਾਰੇ ਫ਼ੋਨ ਹੈ?",
        "odia": f"ହେଲୋ, ମୁଁ {first_name}। ମୁଁ ତଥ୍ୟ ମାଗିଥିଲି, ସେ ବିଷୟରେ ଫୋନ୍ କରିଛନ୍ତି କି?",
    }
    return warm.get(lang, warm["english"])


def list_supported_languages_public() -> list[dict]:
    return [
        {
            "code": spec.code,
            "label": spec.label,
            "native_label": spec.native_label,
            "bcp47": spec.bcp47,
            "stt_mode": spec.stt_mode,
            "featured": spec.featured,
        }
        for spec in SUPPORTED_LANGUAGES.values()
    ]


# Keep the pick-up distinct from the first substantive turn. A caller's
# identity cannot be inferred from their product or from a new cold lead.
_SHORT_HELLO = {
    "english": "Hello?", "hinglish": "Haan, hello?", "hindi": "हाँ, बोलिए।",
    "tamil": "ஹலோ, சொல்லுங்க.", "telugu": "హలో, చెప్పండి.", "kannada": "ಹಲೋ, ಹೇಳಿ.",
    "bengali": "হ্যালো, বলুন।", "marathi": "हॅलो, बोला.", "gujarati": "હેલો, બોલો.",
    "malayalam": "ഹലോ, പറയൂ.", "punjabi": "ਹੈਲੋ ਜੀ, ਦੱਸੋ।", "odia": "ହ୍ୟାଲୋ, କୁହନ୍ତୁ।",
}
_RETURNING = {
    "english": "Hi, yes. We spoke earlier. Go ahead.",
    "hinglish": "Haan, yaad hai. Bataiye.", "hindi": "हाँ, याद है। बताइए।",
    "tamil": "ஆமா, ஞாபகம் இருக்கு. சொல்லுங்க.", "telugu": "ఆ, గుర్తుంది. చెప్పండి.",
    "kannada": "ಹೌದು, ನೆನಪಿದೆ. ಹೇಳಿ.", "bengali": "হ্যাঁ, মনে আছে। বলুন।",
    "marathi": "हो, आठवतंय. बोला.", "gujarati": "હા, યાદ છે. બોલો.",
    "malayalam": "ആ, ഓർമ്മയുണ്ട്. പറയൂ.", "punjabi": "ਹਾਂ ਜੀ, ਯਾਦ ਹੈ। ਦੱਸੋ।",
    "odia": "ହଁ, ମନେ ଅଛି। କୁହନ୍ତୁ।",
}


def pickup(psych, first_name: str, gender: str, *, days: int | None = None,
           callback: dict | None = None) -> str:
    lang = psych.language_style
    if days is not None:
        if lang == "english":
            if callback:
                if callback.get("agenda"):
                    return f"Hi. Did you get the {callback['agenda']} we spoke about?"
                return "Hi, yes, you said you'd call back. Go ahead."
            if days > 1:
                return f"Hi, we spoke about {days} days ago, didn't we?"
        return _RETURNING[lang]
    if psych.call_type == "cold_call":
        if lang == "english" and psych.archetype_key == "hostile_cold_call":
            return "Yes? Who is this?"
        if psych.verbosity == "blunt_short" or psych.patience_score < 45:
            return _SHORT_HELLO[lang]
        if lang == "english" and psych.verbosity == "talkative":
            return "Hello, who's calling, please?"
    elif lang in {"hindi", "hinglish"}:
        # A warm buyer may still wait for the caller to identify themselves.
        if lang == "hindi":
            verb = "बोल रही हूँ" if gender == "female" else "बोल रहा हूँ"
            hello = f"हाँ जी, {first_name} {verb}।"
            if psych.verbosity == "blunt_short":
                return hello
            return hello + (" कौन बोल रहे हैं?" if psych.response_style == "reserved" else " बताइए।")
        hello = f"Hello, {first_name} here."
        if psych.verbosity == "blunt_short":
            return hello
        return hello + (" Kahaan se bol rahe hain?" if psych.response_style == "reserved" else " Haan ji, boliye.")
    elif lang == "english" and psych.verbosity == "blunt_short":
        return f"Hi, {first_name} here. Calling about the pricing?"
    return get_opening_greeting(lang, first_name, gender, call_type=psych.call_type)
