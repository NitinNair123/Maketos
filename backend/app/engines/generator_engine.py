"""Customer World-Model Generator + Pinned Voice Assignment + Lead-Card Info Filter."""

import random
import re
from typing import Literal
from app.config import settings
from app.engines.languages import get_language_spec
from app.engines.spoken_brief import ENQUIRY_PREFIX, ENQUIRY_SUFFIX, STUDY_CONCERN, SUPPORT_CONCERN
from app.models.domain import (
    CallAvailability,
    CustomerPublicIdentity,
    CustomerWorldState,
    DecisionAuthorityProfile,
    DeceptionAndTruthLayer,
    DynamicPsychologicalState,
    PersonaSelfMemory,
    PinnedVoiceProfile,
    PriceProfile,
)

# Verified Voice Catalogs (Assigned ONCE per customer and pinned permanently!)
SARVAM_VOICES = [
    {"voice_id": "shubh", "voice_label": "Sarvam Shubh (Male Conversational)", "gender": "male", "language_code": "hi-IN"},
    {"voice_id": "aditya", "voice_label": "Sarvam Aditya (Male Expressive)", "gender": "male", "language_code": "hi-IN"},
    {"voice_id": "rohan", "voice_label": "Sarvam Rohan (Male Crisp)", "gender": "male", "language_code": "hi-IN"},
    {"voice_id": "kabir", "voice_label": "Sarvam Kabir (Male Calm)", "gender": "male", "language_code": "hi-IN"},
    {"voice_id": "priya", "voice_label": "Sarvam Priya (Female Conversational)", "gender": "female", "language_code": "hi-IN"},
    {"voice_id": "ritu", "voice_label": "Sarvam Ritu (Female Crisp)", "gender": "female", "language_code": "hi-IN"},
    {"voice_id": "kavya", "voice_label": "Sarvam Kavya (Female Warm)", "gender": "female", "language_code": "hi-IN"},
    {"voice_id": "simran", "voice_label": "Sarvam Simran (Female Confident)", "gender": "female", "language_code": "hi-IN"},
]

ELEVENLABS_VOICES = [
    {"voice_id": "cjVigY5qzO86Huf0OWal", "voice_label": "ElevenLabs Eric (Male Conversational)", "gender": "male", "language_code": "en-IN"},
    {"voice_id": "iP95p4xoKVk53GoZ742B", "voice_label": "ElevenLabs Chris (Male Expressive)", "gender": "male", "language_code": "en-IN"},
    {"voice_id": "pNInz6obpgDQGcFmaJgB", "voice_label": "ElevenLabs Adam (Male Firm)", "gender": "male", "language_code": "en-IN"},
    {"voice_id": "EXAVITQu4vr4xnSDxMaL", "voice_label": "ElevenLabs Sarah (Female Confident)", "gender": "female", "language_code": "en-IN"},
    {"voice_id": "cgSgspJ2msm6clMCkdW9", "voice_label": "ElevenLabs Jessica (Female Warm)", "gender": "female", "language_code": "en-IN"},
    {"voice_id": "XrExE9yKIg1WjnnlVkGX", "voice_label": "ElevenLabs Matilda (Female Sharp)", "gender": "female", "language_code": "en-IN"},
]

PERSONA_POOL = [
    # EdTech parents + student + working professionals
    {
        "name": "Rajesh Sharma",
        "gender": "male",
        "age": 44,
        "profession": "Bank Branch Operations Manager",
        "city": "Jaipur",
        "domains": ["edtech", "consumer", "finance"],
    },
    {
        "name": "Priya Nair",
        "gender": "female",
        "age": 38,
        "profession": "Senior QA Lead at IT Services Firm",
        "city": "Bengaluru",
        "domains": ["edtech", "b2b", "consumer"],
    },
    {
        "name": "Vikram Malhotra",
        "gender": "male",
        "age": 34,
        "profession": "D2C E-Commerce Founder",
        "city": "Delhi NCR",
        "domains": ["b2b", "consumer"],
    },
    {
        "name": "Neha Deshmukh",
        "gender": "female",
        "age": 31,
        "profession": "Head of Growth & Operations",
        "city": "Pune",
        "domains": ["b2b", "consumer"],
    },
    {
        "name": "Suresh Iyer",
        "gender": "male",
        "age": 47,
        "profession": "Chartered Accountant & Managing Partner",
        "city": "Chennai",
        "domains": ["edtech", "b2b", "finance"],
    },
    {
        "name": "Ananya Verma",
        "gender": "female",
        "age": 19,
        "profession": "Dropper Student / Aspirant",
        "city": "Lucknow",
        "domains": ["edtech"],
    },
    {
        "name": "Rohan Kulkarni",
        "gender": "male",
        "age": 36,
        "profession": "VP of Sales Operations at Mid-Market SaaS",
        "city": "Mumbai",
        "domains": ["b2b"],
    },
    {
        "name": "Meera Krishnan",
        "gender": "female",
        "age": 41,
        "profession": "Plant Operations & Supply Chain Director",
        "city": "Coimbatore",
        "domains": ["b2b"],
    },
    {
        "name": "Siddharth Joshi",
        "gender": "male",
        "age": 28,
        "profession": "Product Designer at Fintech Startup",
        "city": "Hyderabad",
        "domains": ["consumer", "finance"],
    },
    {
        "name": "Kavita Rao",
        "gender": "female",
        "age": 46,
        "profession": "School Principal & Academic Coordinator",
        "city": "Nagpur",
        "domains": ["edtech", "consumer"],
    },
    {
        "name": "Arjun Nair",
        "gender": "male",
        "age": 32,
        "profession": "Logistics Fleet Owner",
        "city": "Kochi",
        "domains": ["b2b", "finance", "consumer"],
    },
    {
        "name": "Deepika Agarwal",
        "gender": "female",
        "age": 39,
        "profession": "Regional Finance Controller",
        "city": "Ahmedabad",
        "domains": ["b2b", "finance", "edtech"],
    },
    {
        "name": "Manoj Tiwari",
        "gender": "male",
        "age": 51,
        "profession": "Hardware Retail Distributor",
        "city": "Indore",
        "domains": ["b2b", "consumer", "edtech"],
    },
    {
        "name": "Shruti Kulkarni",
        "gender": "female",
        "age": 26,
        "profession": "Independent Marketing Consultant",
        "city": "Chandigarh",
        "domains": ["consumer", "b2b", "finance"],
    },
    {
        "name": "Farhan Siddiqui",
        "gender": "male",
        "age": 35,
        "profession": "Clinic Administrator & Operations Head",
        "city": "Kolkata",
        "domains": ["b2b", "consumer", "finance"],
    },
]

ARCHETYPES = {
    "bargain_hunter": {
        "personality": ["price-focused", "street-smart", "impatient"],
        "speaking_style": "blunt deal-maker who anchors prices hard and compares rupees quickly",
        "orientation": "budget_conscious",
        "disclosure": "negotiating_lowball",
        "expected_mult": 0.62,
        "comfort_mult": 0.76,
        "res_mult": 0.88,
        "cap_mult": 1.02,
        "trust": 38,
        "patience": 60,
        "convertibility": "convertible",
    },
    "quality_skeptic": {
        "personality": ["analytical", "skeptical", "quality-driven"],
        "speaking_style": "calm, asks how they can check big promises for themselves",
        "orientation": "quality_conscious",
        "disclosure": "guarded",
        "expected_mult": 0.90,
        "comfort_mult": 1.00,
        "res_mult": 1.05,
        "cap_mult": 1.35,
        "trust": 34,
        "patience": 65,
        "convertibility": "convertible",
    },
    "burned_past_buyer": {
        "personality": ["cautious", "defensive", "detail-oriented"],
        "speaking_style": "guarded and wary, keeps checking written terms and refund safety nets",
        "orientation": "balanced",
        "disclosure": "context_dependent",
        "expected_mult": 0.78,
        "comfort_mult": 0.90,
        "res_mult": 0.96,
        "cap_mult": 1.15,
        "trust": 26,
        "patience": 58,
        "convertibility": "hard_convertible",
    },
    "busy_impatient_pro": {
        "personality": ["blunt", "concise", "decisive"],
        "speaking_style": "direct and economical, cuts in if the caller rambles",
        "orientation": "quality_conscious",
        "disclosure": "guarded",
        "expected_mult": 0.88,
        "comfort_mult": 1.00,
        "res_mult": 1.02,
        "cap_mult": 1.40,
        "trust": 44,
        "patience": 42,
        "convertibility": "convertible",
    },
    "committee_deferrer": {
        "personality": ["polite", "risk-averse", "consensus-driven"],
        "speaking_style": "courteous but non-committal, frequently cites discussing with family or team",
        "orientation": "balanced",
        "disclosure": "guarded",
        "expected_mult": 0.82,
        "comfort_mult": 0.95,
        "res_mult": 1.00,
        "cap_mult": 1.18,
        "trust": 40,
        "patience": 68,
        "convertibility": "hard_convertible",
    },
    "status_quo_loyalist": {
        "personality": ["settled", "habit-driven", "practical"],
        "speaking_style": "unhurried skeptic who thinks their current setup works fine and resists switching",
        "orientation": "balanced",
        "disclosure": "context_dependent",
        "expected_mult": 0.76,
        "comfort_mult": 0.88,
        "res_mult": 0.95,
        "cap_mult": 1.12,
        "trust": 35,
        "patience": 62,
        "convertibility": "hard_convertible",
    },
    "friendly_time_waster": {
        "personality": ["warm", "chatty", "evasive"],
        "speaking_style": "friendly, upbeat, agrees casually on surface but dodges firm next steps",
        "orientation": "budget_conscious",
        "disclosure": "guarded",
        "expected_mult": 0.72,
        "comfort_mult": 0.85,
        "res_mult": 0.94,
        "cap_mult": 1.08,
        "trust": 46,
        "patience": 76,
        "convertibility": "convertible",
    },
    "hostile_cold_call": {
        "personality": ["irritated", "territorial", "suspicious"],
        "speaking_style": "sharp, annoyed at cold calls; drops politeness fast if pushed or scripted",
        "orientation": "balanced",
        "disclosure": "guarded",
        "expected_mult": 0.80,
        "comfort_mult": 0.92,
        "res_mult": 0.98,
        "cap_mult": 1.20,
        "trust": 22,
        "patience": 36,
        "convertibility": "hard_convertible",
    },
    "analytical_comparer": {
        "personality": ["methodical", "data-driven", "unemotional"],
        "speaking_style": "measured, precise questioner who asks for numbers, benchmarks, and comparisons",
        "orientation": "quality_conscious",
        "disclosure": "context_dependent",
        "expected_mult": 0.86,
        "comfort_mult": 0.98,
        "res_mult": 1.04,
        "cap_mult": 1.28,
        "trust": 36,
        "patience": 66,
        "convertibility": "convertible",
    },
    "unconvertible_already_enrolled": {
        "personality": ["polite", "settled", "curious-only"],
        "speaking_style": "calm and politely firm; already committed elsewhere and not shopping",
        "orientation": "balanced",
        "disclosure": "guarded",
        "expected_mult": 0.70,
        "comfort_mult": 0.80,
        "res_mult": 0.85,
        "cap_mult": 0.90,
        "trust": 45,
        "patience": 55,
        "convertibility": "unconvertible_bad_fit",
    },
}

_B2B_KEYWORDS_RE = re.compile(
    r"\b(?:b2b|saas|erp|crm|enterprise|software|cloud|security|soc2|compliance|inventory|"
    r"manufacturing|supply\s+chain|agency|analytics|automation|payroll|hrms|vendor|smb|ops|workflows?)\b",
    re.I,
)
_CONSUMER_HEALTH_KEYWORDS_RE = re.compile(
    r"\b(?:fitness|nutrition|health|wellness|gym|diet|workout|strength|yoga|pilates|weight\s+loss|personal\s+training)\b",
    re.I,
)
_EDTECH_KEYWORDS_RE = re.compile(
    r"\b(?:edtech|jee|neet|upsc|gate|cat|exam|syllabus|tuition|student|mentorship|bootcamp|online\s+course|batch)\b",
    re.I,
)
_FINANCE_KEYWORDS_RE = re.compile(
    r"\b(?:insurance|wealth|mutual\s+fund|loan|credit|finance|tax|policy|investment)\b",
    re.I,
)

# A setting adds texture without imposing a second, conflicting time limit.
_COLD_CALL_DAILY_CONTEXTS = (
    "At home with a cup of tea.",
    "Sitting at a desk with the phone beside you.",
    "Looking through messages on the sofa.",
    "By the window at home.",
    "At a table with a notebook open.",
    "Listening to the radio at home.",
)


def choose_call_availability(
    call_type: Literal["cold_call", "warm_inbound", "followup"], rng: random.Random,
) -> CallAvailability:
    """Sample attention at pickup independently of personality and buying intent."""
    # Percentages of calls with limited time and with a momentary distraction.
    limited, distracted = {
        "cold_call": (15, 15),
        "warm_inbound": (7, 10),
        "followup": (4, 6),
    }[call_type]
    roll = rng.randrange(100)
    if roll < limited:
        return "limited"
    if roll < limited + distracted:
        return "distracted"
    return "available"


def native_voice_name(gender: str) -> str:
    return "Achird" if gender == "male" else "Fola"


def _infer_product_domain(
    product_name: str,
    category: str = "",
    short_description: str = "",
    target_buyer_summary: str = "",
    selling_price: float = 0.0,
) -> str:
    combined = f"{product_name} {category} {short_description} {target_buyer_summary}"
    if _CONSUMER_HEALTH_KEYWORDS_RE.search(combined):
        return "consumer"
    if _EDTECH_KEYWORDS_RE.search(combined):
        return "edtech"
    if _B2B_KEYWORDS_RE.search(combined) or selling_price >= 50_000:
        return "b2b"
    if _FINANCE_KEYWORDS_RE.search(combined):
        return "finance"
    return "consumer"


def _round_price(amount: float, selling_price: float) -> float:
    """Adaptive rounding so low-ticket products (₹999) don't collapse to ₹100 or ₹0."""
    if selling_price >= 5000:
        return max(100.0, float(round(amount, -2)))
    if selling_price >= 500:
        return max(50.0, float(round(amount / 50.0) * 50))
    return max(1.0, float(round(amount)))


def _build_persona_self_memory(
    rng: random.Random,
    domain: str,
    persona: dict,
    product_name: str,
    true_comp_name: str,
    authority: DecisionAuthorityProfile,
) -> PersonaSelfMemory:
    """Build a coherent, domain-matched personal backstory so the persona always knows who they are."""
    city = persona["city"]
    profession = persona["profession"]
    age = persona["age"]
    stakeholder = authority.final_decision_maker

    if domain == "edtech":
        if age <= 22:
            attempt_pct = rng.choice(["84 percentile", "88 percentile", "81 percentile"])
            weak_subj = rng.choice(["Organic Chemistry and Rotational Physics", "Calculus and Electrostatics", "Physics numericals"])
            return PersonaSelfMemory(
                buying_for="Myself — preparing for next year's JEE Main & Advanced attempt",
                current_situation=f"Drop-year aspirant in {city}; scored {attempt_pct} last attempt and studying 8-9 hours daily at home.",
                specific_pain_point=f"When I get stuck on {weak_subj} late in the evening, I have nobody to ask right then.",
                daily_context="Self-study 7 AM to 1 PM, mock test analysis 4 PM to 6 PM, free for live classes after 6 PM.",
                family_or_team_context=(
                    f"Living with parents in {city}; {stakeholder} funds the fees and reviews refund and value terms carefully."
                    if stakeholder != "self"
                    else f"Living with family in {city} and managing my own study schedule."
                ),
                current_alternative_used=f"Free YouTube playlists plus checking out {true_comp_name}.",
            )
        child_desc = rng.choice(["my son in Class 11 (CBSE)", "my daughter in Class 12 (CBSE)", "my son in Class 12"])
        mock_pct = rng.choice(["74-78 percentile", "78-82 percentile", "70-75 percentile"])
        return PersonaSelfMemory(
            buying_for=f"{child_desc} preparing for competitive exams",
            current_situation=f"School marks are fine (~85%). In {city} the mock test result hardly changes ({mock_pct}).",
            specific_pain_point=STUDY_CONCERN,
            daily_context=f"Workdays (9:30 AM-6:30 PM) as {profession}; I mostly get to check how my child is doing in the evenings and on weekends.",
            family_or_team_context=(
                f"Household in {city}; usually discuss major fee commitments with my {stakeholder}."
                if stakeholder != "self"
                else f"Household in {city}; I handle all education decisions directly."
            ),
            current_alternative_used=f"Local tuition teacher and comparing {true_comp_name}.",
        )

    if domain == "b2b":
        team_size = rng.choice([12, 18, 25, 40, 65])
        monthly_vol = rng.choice(["600+ monthly inquiries", "1,200+ monthly orders", "400+ active client accounts", "80+ daily dispatch tickets"])
        return PersonaSelfMemory(
            buying_for=f"My {team_size}-person team at our {city}-based business",
            current_situation=f"Managing {monthly_vol} across spreadsheets, WhatsApp groups, and disconnected legacy tools.",
            specific_pain_point="Manual follow-ups and broken sync cause weekly reporting delays and missed revenue/stockouts.",
            daily_context=f"Regular work hours for reviews and operations 10 AM-7 PM as {profession}.",
            family_or_team_context=(
                f"Coordinate closely with {stakeholder}, who requires clear ROI, SLA terms, and low migration disruption."
                if stakeholder != "self"
                else f"Lead a {team_size}-person team in {city} and own tool procurement decisions."
            ),
            current_alternative_used=f"Excel sheets + manual trackers while benchmarking {true_comp_name}.",
        )

    if domain == "finance":
        horizon = rng.choice(["5-year family protection & tax goal", "3-5 year medium-term wealth & safety plan", "annual coverage upgrade"])
        return PersonaSelfMemory(
            buying_for="Myself and immediate family financial planning",
            current_situation=f"Working as {profession} in {city}, reviewing options for a {horizon}.",
            specific_pain_point="Hidden charges, fine-print exclusions, and agents who disappear once the policy/plan is sold.",
            daily_context="Weekday office hours 9:30 AM-7 PM; prefer concise numbers and written terms.",
            family_or_team_context=(
                f"Based in {city}; review major financial commitments with my {stakeholder}."
                if stakeholder != "self"
                else f"Based in {city} and manage my own financial decisions."
            ),
            current_alternative_used=f"Existing bank advisor plan and comparing {true_comp_name}.",
        )

    # Consumer / Health / Fitness / General
    goal = rng.choice(
        ["building a consistent 4-day routine without burnout", "fixing inconsistent habits and seeing measurable results in 90 days", "finding reliable personalized guidance"]
    )
    return PersonaSelfMemory(
        buying_for="Myself",
        current_situation=f"Working full-time as {profession} in {city}, focused on {goal}.",
        specific_pain_point="Previously paid for generic programs and dropped off after 3 weeks because nobody followed up.",
        daily_context="Weekday schedule 9:30 AM-7:30 PM; can realistically spare 45 minutes mornings or weekends.",
        family_or_team_context=(
            f"Living in {city}; usually run larger personal spends past my {stakeholder}."
            if stakeholder != "self"
            else f"Living in {city} and make my own everyday purchasing decisions."
        ),
        current_alternative_used=f"Free apps / DIY routine and comparing {true_comp_name}.",
    )


GEMINI_FEMALE_VOICES = ("Kore", "Aoede", "Leda")
GEMINI_MALE_VOICES = ("Puck", "Charon", "Fenrir")


def select_pinned_voice(gender: str, language_style: str, preferred_strategy: str | None = None) -> PinnedVoiceProfile:
    strategy = (preferred_strategy or settings.default_voice_strategy or "sarvam").lower()
    has_sarvam = bool(settings.sarvam_api_key.strip())
    has_eleven = bool(settings.elevenlabs_api_key.strip())
    has_gemini = bool(settings.gemini_api_key.strip())
    lang_spec = get_language_spec(language_style)

    def _pick(pool: list[dict], prov: str) -> PinnedVoiceProfile:
        gender_matches = [v for v in pool if v["gender"] == gender] or pool
        chosen = dict(random.choice(gender_matches))
        if prov == "sarvam":
            chosen["language_code"] = lang_spec.bcp47
            chosen["voice_label"] = f"{chosen['voice_label']} · {lang_spec.label}"
        return PinnedVoiceProfile(provider=prov, **chosen)  # type: ignore[arg-type]

    def _pick_gemini() -> PinnedVoiceProfile:
        pool = GEMINI_FEMALE_VOICES if gender == "female" else GEMINI_MALE_VOICES
        voice = random.choice(pool)
        return PinnedVoiceProfile(
            provider="gemini",
            voice_id=voice,
            voice_label=f"{voice} · Gemini TTS",
            gender=gender,  # type: ignore[arg-type]
            language_code=lang_spec.bcp47,
        )

    if strategy == "silent_dev":
        return PinnedVoiceProfile(
            provider="browser_fallback",
            voice_id=f"browser-{gender}-in",
            voice_label=f"Browser Indian {gender.title()} (0 Credits)",
            gender=gender,  # type: ignore[arg-type]
            language_code=lang_spec.bcp47,
        )
    if strategy == "gemini_live" and has_gemini:
        preset = native_voice_name(gender)
        return PinnedVoiceProfile(
            provider="gemini_live",
            voice_id=preset,
            voice_label=f"{preset} · Gemini Live WebRTC",
            gender=gender,  # type: ignore[arg-type]
            language_code=lang_spec.bcp47,
        )
    if strategy == "gemini" and has_gemini:
        return _pick_gemini()
    if strategy == "sarvam" and has_sarvam:
        return _pick(SARVAM_VOICES, "sarvam")
    if strategy == "elevenlabs" and has_eleven:
        return _pick(ELEVENLABS_VOICES, "elevenlabs")

    # Hackathon Sarvam-first auto strategy: prefer Sarvam across ALL 11 Indian languages when key is configured
    if has_sarvam:
        return _pick(SARVAM_VOICES, "sarvam")
    if has_gemini:
        return _pick_gemini()
    if has_eleven:
        return _pick(ELEVENLABS_VOICES, "elevenlabs")

    return PinnedVoiceProfile(
        provider="browser_fallback",
        voice_id=f"browser-{gender}-in",
        voice_label=f"Browser Indian {gender.title()} (0 Credits)",
        gender=gender,  # type: ignore[arg-type]
        language_code=lang_spec.bcp47,
    )


def generate_customer_world_state(
    product_name: str,
    selling_price: float,
    verified_facts: dict,
    difficulty: str = "medium",
    language_style: str = "hinglish",
    archetype_override: str | None = None,
    voice_strategy_override: str | None = None,
    seed: int | None = None,
    product_category: str = "",
    product_description: str = "",
    target_buyer_summary: str = "",
    call_type: Literal["cold_call", "warm_inbound"] = "warm_inbound",
) -> CustomerWorldState:
    rng = random.Random(seed)
    domain = _infer_product_domain(
        product_name=product_name,
        category=product_category,
        short_description=product_description,
        target_buyer_summary=target_buyer_summary,
        selling_price=selling_price,
    )
    eligible_personas = [p for p in PERSONA_POOL if domain in p["domains"]] or PERSONA_POOL
    lang_spec = get_language_spec(language_style)
    regional_matches = [p for p in eligible_personas if p["city"] in lang_spec.city_affinity]
    persona = rng.choice(regional_matches or eligible_personas)

    if archetype_override and archetype_override in ARCHETYPES:
        arch_key = archetype_override
    else:
        pool_keys = list(ARCHETYPES.keys())
        if difficulty == "easy":
            pool_keys = ["bargain_hunter", "quality_skeptic"]
        elif difficulty == "medium":
            # 15-18% chance of unconvertible lead on medium/hard so trainees learn lead qualification!
            pool_keys = ["bargain_hunter", "quality_skeptic", "burned_past_buyer", "busy_impatient_pro"]
            if rng.random() < 0.18:
                pool_keys.append("unconvertible_already_enrolled")
        if call_type == "warm_inbound":
            pool_keys = [k for k in pool_keys if k != "hostile_cold_call"]
        arch_key = rng.choice(pool_keys)

    arch = ARCHETYPES[arch_key]
    diff_patience_mod = {"easy": +15, "medium": 0, "hard": -12}.get(difficulty, 0)
    diff_res_mod = {"easy": 1.08, "medium": 1.0, "hard": 0.94}.get(difficulty, 1.0)

    expected = _round_price(selling_price * arch["expected_mult"], selling_price)
    comfort = _round_price(selling_price * arch["comfort_mult"], selling_price)
    init_res = _round_price(selling_price * arch["res_mult"] * diff_res_mod, selling_price)
    hard_cap = _round_price(max(init_res * 1.08, selling_price * arch["cap_mult"]), selling_price)

    # Knowledge profile is randomized INDEPENDENTLY from personality/age/profession!
    knowledge = rng.choice(
        ["uninformed", "casual_researcher", "well_informed", "experienced_buyer", "confidently_misinformed"]
    )

    competitors = verified_facts.get("competitors") or [
        {"name": "a lower-priced competitor", "typical_price": _round_price(selling_price * 0.65, selling_price)}
    ]
    comp = rng.choice(competitors)
    true_comp_name = comp.get("name", "Market Alternative")
    true_comp_price = float(comp.get("typical_price") or _round_price(selling_price * 0.7, selling_price))

    # Strategic Deception: Bargain hunters & negotiators understate budget & competitor price!
    claimed_budget = _round_price(expected * 0.85, selling_price) if arch["disclosure"] == "negotiating_lowball" else None
    claimed_comp_offer = (
        _round_price(true_comp_price * 0.85, selling_price) if rng.random() < 0.65 else true_comp_price
    )

    raw_misconceptions = verified_facts.get("common_misconceptions") or [
        product_name + SUPPORT_CONCERN,
        "Cheaper alternatives offer the exact same core value without paying a premium",
    ]
    chosen_misconceptions = rng.sample(raw_misconceptions, k=min(2, len(raw_misconceptions)))

    # Contextual Decision Authority scaled by ticket size AND product domain!
    if selling_price < 2000:
        authority = DecisionAuthorityProfile(
            authority_type="independent",
            final_decision_maker="self",
            approval_required=False,
            uses_authority_as_fake_excuse=False,
        )
    elif domain == "b2b":
        needs_real_approval = selling_price > 80_000 or (rng.random() < 0.45)
        fake_excuse = (not needs_real_approval) and (rng.random() < 0.35)
        stakeholder = "Finance Head & Operations Director" if selling_price > 80_000 else rng.choice(
            ["co-founder", "IT Head", "Finance Manager"]
        )
        authority = DecisionAuthorityProfile(
            authority_type="gatekeeper" if selling_price > 80_000 else ("shared" if needs_real_approval else "independent"),
            final_decision_maker=stakeholder if (needs_real_approval or fake_excuse) else "self",
            approval_required=needs_real_approval,
            stakeholder_objections=[f"{stakeholder} wants ROI breakdown, SLA terms, and implementation timeline"],
            uses_authority_as_fake_excuse=fake_excuse,
        )
    elif selling_price <= 100_000:
        needs_real_approval = rng.random() < 0.35
        fake_excuse = (not needs_real_approval) and (rng.random() < 0.40)
        stakeholder = "spouse" if persona["age"] >= 28 else "father"
        authority = DecisionAuthorityProfile(
            authority_type="shared" if needs_real_approval else "independent",
            final_decision_maker=stakeholder if (needs_real_approval or fake_excuse) else "self",
            approval_required=needs_real_approval,
            stakeholder_objections=[f"{stakeholder.title()} wants written refund terms and comparison clarity"],
            uses_authority_as_fake_excuse=fake_excuse,
        )
    else:
        authority = DecisionAuthorityProfile(
            authority_type="gatekeeper",
            final_decision_maker="Finance Head & Department Director",
            approval_required=True,
            stakeholder_objections=["Requires ROI breakdown and implementation timeline document"],
            uses_authority_as_fake_excuse=False,
        )

    if arch["convertibility"] == "unconvertible_bad_fit":
        unconv_reason = (
            f"Already signed an annual contract with {true_comp_name} 10 days ago and team onboarding is underway."
            if domain == "b2b"
            else f"Already paid for {true_comp_name} 10 days ago and satisfied with the experience so far."
        )
    else:
        unconv_reason = None

    # Domain-appropriate lead sources & past experiences (never leak EdTech copy into B2B/Consumer!)
    if domain == "edtech":
        lead_sources = [
            "Downloaded syllabus brochure from website yesterday",
            "Clicked Instagram ad comparison reel",
            "Attended free Sunday webinar for 20 minutes",
            "Submitted pricing inquiry form late last night",
        ]
        past_experiences = [
            "Bought an online course last year where promised mentor calls stopped after month 1.",
            "Comparing 3 coaching options carefully this week after mixed reviews from a colleague.",
            "First time evaluating an online batch seriously; wary of pushy sales promises.",
        ]
    elif domain == "b2b":
        lead_sources = [
            "Requested a product demo on the website yesterday",
            "Downloaded ROI & implementation case study PDF",
            "Clicked LinkedIn comparison ad",
            "Submitted enterprise pricing inquiry form",
        ]
        past_experiences = [
            "Signed up with a software vendor last year whose post-sales support vanished after onboarding.",
            "Comparing 3 vendor proposals this quarter after mixed feedback from another team.",
            "Tired of bloated tools that promise quick setup but take months of internal effort.",
        ]
    else:
        lead_sources = [
            "Submitted pricing inquiry form on the website yesterday",
            "Clicked social media comparison ad",
            "Browsed plan comparison page and requested a callback",
            "Signed up for a free intro guide last night",
        ]
        past_experiences = [
            "Paid for a similar service last year where support dropped off right after signup.",
            "Comparing 3 options carefully this week after mixed reviews from a friend.",
            "First time seriously evaluating this category; cautious about big promises.",
        ]

    brushoff = (
        ["WhatsApp pe details bhej dijiye, weekend pe dekhte hain."]
        if language_style == "hinglish"
        else ["Email me the details, I'll review it over the weekend."]
    )

    self_memory = _build_persona_self_memory(
        rng=rng,
        domain=domain,
        persona=persona,
        product_name=product_name,
        true_comp_name=true_comp_name,
        authority=authority,
    )

    is_cold_call = call_type == "cold_call"
    if is_cold_call:
        lead_source_value = "Cold outbound call (unsolicited)"
        background_summary_value = f"{persona['profession']} based in {persona['city']}."
        known_requirement_value = (
            "Unsolicited cold call — prospect has NOT inquired and does not know your company or product yet."
        )
        self_memory.usual_schedule = self_memory.daily_context
        self_memory.daily_context = rng.choice(_COLD_CALL_DAILY_CONTEXTS)
        initial_trust = max(20, arch["trust"] - 10)
        initial_patience = max(45, max(25, min(95, arch["patience"] + diff_patience_mod)) - 10)
    else:
        lead_source_value = rng.choice(lead_sources) + " · Requested more information"
        background_summary_value = f"{persona['profession']} based in {persona['city']} evaluating {product_name}."
        known_requirement_value = ENQUIRY_PREFIX + product_name + ENQUIRY_SUFFIX
        initial_trust = arch["trust"]
        initial_patience = max(25, min(95, arch["patience"] + diff_patience_mod))

    pinned_voice = select_pinned_voice(
        gender=persona["gender"],
        language_style=language_style,
        preferred_strategy=voice_strategy_override,
    )

    # Keep individual variation inside each archetype rather than assigning
    # the same terse distribution to every buyer.
    styles = {
        "friendly_time_waster": ("moderate", "talkative", "talkative"),
        "analytical_comparer": ("moderate", "moderate", "talkative"),
        "committee_deferrer": ("blunt_short", "moderate", "talkative"),
        "status_quo_loyalist": ("blunt_short", "moderate", "moderate"),
    }
    verbosity = rng.choice(styles.get(arch_key, ("blunt_short", "blunt_short", "moderate")))
    return CustomerWorldState(
        identity=CustomerPublicIdentity(
            full_name=persona["name"],
            age=persona["age"],
            profession=persona["profession"],
            city=persona["city"],
            lead_source=lead_source_value,
            background_summary=background_summary_value,
            known_requirement=known_requirement_value,
            speaking_style=arch.get("speaking_style", "natural conversational Indian phone caller"),
        ),
        self_memory=self_memory,
        pinned_voice=pinned_voice,
        price=PriceProfile(
            product_selling_price=selling_price,
            expected_price=expected,
            comfortable_price=comfort,
            initial_reservation_price=init_res,
            current_reservation_price=init_res,
            hard_budget_cap=hard_cap,
            buyer_value_orientation=arch["orientation"],  # type: ignore[arg-type]
            budget_disclosure_style=arch["disclosure"],  # type: ignore[arg-type]
        ),
        truth=DeceptionAndTruthLayer(
            true_budget=hard_cap,
            true_competitor_name=true_comp_name,
            true_competitor_price=true_comp_price,
            true_purchase_urgency=rng.randint(40, 80),
            convertibility=arch["convertibility"],  # type: ignore[arg-type]
            unconvertible_reason=unconv_reason,
            past_purchase_experience=rng.choice(past_experiences),
            misconceptions=list(chosen_misconceptions),
            unresolved_misconceptions=list(chosen_misconceptions),
            skepticism_triggers=["Vague 'trust us' claims without concrete numbers or clear terms"],
            claimed_budget=claimed_budget,
            claimed_competitor_offer=claimed_comp_offer,
            polite_brushoff_excuses=brushoff,
        ),
        authority=authority,
        psych=DynamicPsychologicalState(
            archetype_key=arch_key,
            permanent_personality=arch["personality"],
            knowledge_profile=knowledge,  # type: ignore[arg-type]
            language_style=language_style,  # type: ignore[arg-type]
            call_type=call_type,
            verbosity=verbosity,  # type: ignore[arg-type]
            directness=rng.choice(["direct", "indirect_polite"]),  # type: ignore[arg-type]
            initial_mood=rng.choice(["cautious", "curious", "skeptical", "focused"]),
            # Keep the conversational style stable across reconnects and provider changes.
            response_style=rng.choice(["practical", "reflective", "reserved", "inquisitive"]),
            call_availability=choose_call_availability(call_type, rng),
            current_emotion="guarded",
            trust_score=initial_trust,
            patience_score=initial_patience,
            perceived_value_score=40,
        ),
    )


def filter_lead_card_for_trainee(state: CustomerWorldState, lead_info_level: str = "basic") -> dict:
    """Strictly filters pre-call CRM card; NEVER exposes hidden truth, reservation price, or archetype."""
    ident = state.identity
    if lead_info_level == "minimal":
        return {
            "level": "minimal",
            "full_name": ident.full_name,
            "lead_source": ident.lead_source,
        }
    if lead_info_level == "detailed":
        return {
            "level": "detailed",
            "full_name": ident.full_name,
            "age": ident.age,
            "profession": ident.profession,
            "city": ident.city,
            "lead_source": ident.lead_source,
            "background_summary": ident.background_summary,
            "known_requirement": ident.known_requirement,
            "preferred_language": state.psych.language_style,
        }
    # Default: "basic" CRM card
    return {
        "level": "basic",
        "full_name": ident.full_name,
        "age": ident.age,
        "profession": ident.profession,
        "city": ident.city,
        "lead_source": ident.lead_source,
        "preferred_language": state.psych.language_style,
    }
