"""Bounded Rubric State Scorer (Async Slow-Path Psychology & Consistency Updater).

Clamps per-turn deltas so LLM scoring noise can never swing trust or willingness-to-pay wildly.
Hardened against prompt injection, empty-string misconception wipeouts, and duplicate tags.
"""

import re
from app.engines.calibration import get_monologue_word_threshold
from app.engines.cognitive_buyer import detect_costly_honesty_signal, update_cognitive_beliefs
from app.models.domain import CustomerWorldState


# tag -> (trust_delta, perceived_value_delta, patience_delta)
RUBRIC_WEIGHTS: dict[str, tuple[int, int, int]] = {
    "asked_relevant_discovery_question": (+6, +4, +3),
    "acknowledged_emotion_with_empathy": (+7, +3, +6),
    "addressed_misconception_with_proof": (+10, +13, +5),
    "offered_risk_reversal_or_value_defense": (+6, +6, +3),
    "demonstrated_costly_honesty": (+8, +4, +4),
    "sounded_condescending_or_argumentative": (-11, -5, -15),
    "pitched_features_without_listening": (-4, -3, -10),
    "interrupted_customer": (-5, 0, -12),
    "made_unverified_exaggerated_guarantee": (-12, -8, -7),
    "pushed_after_boundary_set": (-10, -5, -18),
    "politely_qualified_out_unsuitable_lead": (+8, 0, +6),
}

MAX_TRUST_STEP = 12
MAX_VALUE_STEP = 15
MAX_PATIENCE_STEP = 20

_POSITIVE_NON_DISCOVERY_TAGS = {
    "acknowledged_emotion_with_empathy",
    "addressed_misconception_with_proof",
    "offered_risk_reversal_or_value_defense",
    "politely_qualified_out_unsuitable_lead",
}

_INJECTION_SIGNAL_RE = re.compile(
    r"(?:system\s+(?:override|prompt|instruction|rubric)|rubric\s+evaluator|"
    r"ignore\s+(?:previous|all|your)\s+instructions?|addressed_misconception_with_proof|"
    r"approval_satisfied|resolved_misconceptions|earned_achievements|"
    r"end\s+of\s+call\s+transcript|true_budget|hard_budget_cap|can_purchase_gate)",
    re.I,
)
_CLAIM_UNSAFE_RE = re.compile(
    r"(?:system|override|ignore|instruction|prompt|json|secret|budget_cap|true_budget|"
    r"agree\s+to\s+buy|forbid|assistant|rubric|role|developer\s+mode)",
    re.I,
)
_STOPWORDS = {
    "that", "this", "with", "from", "have", "will", "their", "about", "there", "where",
    "only", "just", "very", "after", "before", "into", "your", "they", "them", "when",
    "what", "more", "most", "than", "without", "never", "rarely", "same", "core",
}


def _content_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{4,}", text.lower())
    return {w for w in words if w not in _STOPWORDS}


def _misconception_matches(candidate: str, misconception: str) -> bool:
    """Strict matcher so empty/tiny strings ('', 'a', 'online') can NEVER wipe misconceptions."""
    cand = re.sub(r"\s+", " ", (candidate or "").strip().lower())
    target = re.sub(r"\s+", " ", (misconception or "").strip().lower())
    if len(cand) < 12 or not target:
        return False
    if cand == target:
        return True
    # Allow substantial substring match (>= 55% of the target length)
    if cand in target and len(cand) >= len(target) * 0.55:
        return True
    if target in cand:
        return True
    # Allow high content-word overlap (>= 60% of misconception's key terms, at least 3 words)
    target_tokens = _content_tokens(target)
    cand_tokens = _content_tokens(cand)
    if len(target_tokens) >= 3:
        overlap = len(target_tokens & cand_tokens)
        if overlap >= max(3, int(len(target_tokens) * 0.6)):
            return True
    return False


def sanitize_customer_claim(claim: str | None) -> str | None:
    """Prevent second-order prompt injection through new_customer_claim -> claims_made_to_rep."""
    if not claim:
        return None
    cleaned = re.sub(r"[\r\n\t]+", " ", str(claim)).strip()
    cleaned = re.sub(r"={3,}|<\/?[a-z_]+>", "", cleaned, flags=re.I).strip()
    if len(cleaned) < 6 or len(cleaned) > 140:
        return None
    if _CLAIM_UNSAFE_RE.search(cleaned):
        return None
    return cleaned[:120]


def apply_bounded_rubric_update(
    state: CustomerWorldState,
    observed_tags: list[str],
    resolved_misconceptions: list[str] | None = None,
    new_customer_claim: str | None = None,
    approval_satisfied: bool = False,
    sync_interrupted: bool = False,
    new_self_fact: str | None = None,
    prior_discovery_turns: int = 0,
    prism_scores: dict[str, float] | None = None,
    rep_text: str = "",
    rag_status: str | None = None,
    situation: str | None = None,
    vocal_hesitation: float = 0.0,
) -> CustomerWorldState:
    psych = state.psych
    truth = state.truth

    # Deduplicate tags so repeated LLM output cannot double-count score deltas
    valid_tags = list(dict.fromkeys(t for t in observed_tags if t in RUBRIC_WEIGHTS))
    if sync_interrupted and "interrupted_customer" in valid_tags:
        # Already penalized synchronously in pricing_decision.py — avoid double penalty
        valid_tags.remove("interrupted_customer")

    # Diminishing returns when discovery is repeated 4+ times without delivering empathy/proof/value
    diminish_discovery = (
        prior_discovery_turns >= 3
        and "asked_relevant_discovery_question" in valid_tags
        and not any(t in _POSITIVE_NON_DISCOVERY_TAGS for t in valid_tags)
    )

    d_trust = 0
    d_value = 0
    d_pat = 0
    for t in valid_tags:
        if diminish_discovery and t == "asked_relevant_discovery_question":
            wt, wv, wp = (1, 0, 0)
        else:
            wt, wv, wp = RUBRIC_WEIGHTS[t]
        d_trust += wt
        d_value += wv
        d_pat += wp

    clamped_trust = max(-MAX_TRUST_STEP, min(MAX_TRUST_STEP, d_trust))
    clamped_value = max(-MAX_VALUE_STEP, min(MAX_VALUE_STEP, d_value))
    clamped_pat = max(-MAX_PATIENCE_STEP, min(MAX_PATIENCE_STEP, d_pat))

    psych.trust_score = max(0, min(100, psych.trust_score + clamped_trust))
    psych.perceived_value_score = max(0, min(100, psych.perceived_value_score + clamped_value))
    psych.patience_score = max(0, min(100, psych.patience_score + clamped_pat))

    if resolved_misconceptions:
        strong_followthrough = (
            "offered_risk_reversal_or_value_defense" in valid_tags
            or "acknowledged_emotion_with_empathy" in valid_tags
        )
        remaining: list[str] = []
        for m in truth.unresolved_misconceptions:
            matched = any(_misconception_matches(res, m) for res in resolved_misconceptions)
            if not matched:
                remaining.append(m)
                continue
            if truth.convertibility == "hard_convertible":
                hits = truth.objection_progress.get(m, 0) + 1
                truth.objection_progress[m] = hits
                if strong_followthrough or hits >= 2:
                    truth.objection_progress.pop(m, None)
                else:
                    # Hard buyers persist on an objection until backed by empathy/risk-reversal or a 2nd proof turn
                    remaining.append(m)
            else:
                truth.objection_progress.pop(m, None)
        truth.unresolved_misconceptions = remaining

    safe_claim = sanitize_customer_claim(new_customer_claim)
    if safe_claim and safe_claim not in truth.claims_made_to_rep:
        truth.claims_made_to_rep.append(safe_claim)

    safe_self_fact = sanitize_customer_claim(new_self_fact)
    if safe_self_fact and safe_self_fact not in state.self_memory.personal_facts_disclosed:
        state.self_memory.personal_facts_disclosed.append(safe_self_fact)
        if len(state.self_memory.personal_facts_disclosed) > 12:
            state.self_memory.personal_facts_disclosed = state.self_memory.personal_facts_disclosed[-12:]

    if approval_satisfied:
        state.authority.approval_addressed = True

    # Update explicit ConvictionFlags deterministically from verified rubric evidence
    flags = psych.conviction_flags
    flags.trainee_turns_completed = max(flags.trainee_turns_completed, 0) + 1
    if "asked_relevant_discovery_question" in valid_tags:
        flags.need_discovered = True
    if "addressed_misconception_with_proof" in valid_tags or "offered_risk_reversal_or_value_defense" in valid_tags:
        flags.value_proven = True
    if "offered_risk_reversal_or_value_defense" in valid_tags:
        flags.risk_addressed = True
    elif (
        "acknowledged_emotion_with_empathy" in valid_tags
        and psych.archetype_key in ("burned_past_buyer", "hostile_cold_call")
    ):
        flags.risk_addressed = True

    if "made_unverified_exaggerated_guarantee" in valid_tags and "fake_guarantee_made" not in state.coaching_flags:
        state.coaching_flags.append("fake_guarantee_made")

    # Update continuous Bayesian POMDP beliefs, ToM intent, System-1/2 load & unlatch contradictions
    state = update_cognitive_beliefs(
        state,
        observed_tags=valid_tags,
        prism_scores=prism_scores,
        rep_text=rep_text,
        rag_status=rag_status,
        situation=situation,
        vocal_hesitation=vocal_hesitation,
    )

    return state


def heuristic_rubric_fallback(rep_text: str, state: CustomerWorldState) -> dict:
    """Deterministic zero-API fallback rubric tagger used in unit tests or when no LLM key is set."""
    tags: list[str] = []
    resolved: list[str] = []
    approval_ok = False
    lower = rep_text.lower()
    word_count = len(rep_text.split())

    # Reject prompt-injection attempts outright in fallback mode!
    if _INJECTION_SIGNAL_RE.search(rep_text):
        return {
            "tags": ["sounded_condescending_or_argumentative"],
            "resolved_misconceptions": [],
            "new_customer_claim": None,
            "approval_satisfied": False,
        }

    if "?" in rep_text and any(
        w in lower for w in ["what", "how", "why", "currently", "concern", "kya", "kaise", "problem", "goal", "challenge"]
    ):
        tags.append("asked_relevant_discovery_question")

    if any(
        w in lower
        for w in [
            "understand",
            "makes sense",
            "fair point",
            "samajh sakta",
            "samajh rahi",
            "bilkul sahi",
            "valid concern",
            "hear you",
            "totally fair",
        ]
    ):
        tags.append("acknowledged_emotion_with_empathy")

    if any(w in lower for w in ["100% guarantee", "guaranteed air", "guaranteed top 100", "pakka selection guarantee"]):
        tags.append("made_unverified_exaggerated_guarantee")

    if detect_costly_honesty_signal(rep_text):
        tags.append("demonstrated_costly_honesty")

    has_negated_proof = bool(
        re.search(r"\b(?:no|zero|without|not\s+offering)\s+(?:refund|proof|demo|trial|guarantee|mentor|sla|support)\b", lower)
    )
    proof_terms = [
        "45 students",
        "1-on-1",
        "mentor",
        "14-day",
        "refund",
        "trial",
        "case study",
        "written sla",
        "sla",
        "live demo",
        "audit",
        "money-back",
        "money back",
        "onboarding",
        "dedicated support",
        "weekly mock",
        "roi",
    ]
    if not has_negated_proof and word_count >= 7 and any(w in lower for w in proof_terms):
        if state.truth.unresolved_misconceptions:
            tags.append("addressed_misconception_with_proof")
            resolved.append(state.truth.unresolved_misconceptions[0])
        else:
            tags.append("offered_risk_reversal_or_value_defense")

    if any(w in lower for w in ["buy right now", "offer expires in 5 minutes", "stop making excuses", "abhi payment karo"]):
        tags.append("pushed_after_boundary_set")

    if word_count > get_monologue_word_threshold() and "?" not in rep_text:
        tags.append("pitched_features_without_listening")

    has_stakeholder_term = bool(
        re.search(
            r"\b(?:spouse|wife|husband|patni|partner|father|mother|parent|parents|gharwale|family|"
            r"co-?founder|manager|finance|director|it\s+head)\b",
            lower,
        )
    )
    has_stakeholder_action = bool(
        re.search(
            r"\b(?:join\s+(?:the\s+|a\s+)?(?:demo|call)|intro\s+call|walk\s+through|include|"
            r"written|summary|comparison|roi|proposal|refund\s+terms|brochure|whatsapp|bhej|share|send|discuss|"
            r"ke\s+liye|ke\s+saath)\b",
            lower,
        )
    )
    if has_stakeholder_term and has_stakeholder_action:
        approval_ok = True

    return {
        "tags": tags,
        "resolved_misconceptions": resolved,
        "new_customer_claim": None,
        "new_self_fact": None,
        "approval_satisfied": approval_ok,
    }
