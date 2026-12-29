"""Computational Cognitive Buyer Engine (<1ms pure Python, zero external deps).

Replaces rigid sticky-boolean checklists with four grounded human-decision mechanisms:
1. Bayesian POMDP Belief-State Updating (mean belief + epistemic uncertainty) fed by continuous
   Sarvam Prism probabilities and in-call RAG verification — supports evidence accumulation AND
   contradiction decay / flag unlatching.
2. Kahneman Prospect Theory (asymmetric loss aversion lambda) + Multi-Attribute Utility (MAUT)
   with per-archetype weights, Peak-End memory, and a Drift-Diffusion commitment threshold.
3. Bayesian Theory of Mind (ToM) over salesperson intent: P(Trusted Advisor | utterances) with
   Costly Honesty Signal detection (candidly admitting fit limits builds rapid trust; fake
   scarcity collapses credibility).
4. Dual-Process System-1 / System-2 Cognitive Load Gating: driving, occupied, or friction-overloaded
   buyers attenuate dense analytical monologues until attention is earned.

Hard safety barriers (hard_budget_cap, unconvertible_bad_fit, external approval veto, zero secret
leaks) remain strictly enforced.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

from app.engines.offer_parser import SyncTurnSignals
from app.models.domain import BeliefDimension, CognitiveBuyerState, CustomerWorldState


@dataclass(frozen=True)
class ArchetypeCognitiveProfile:
    w_need: float
    w_value: float
    w_risk: float
    w_price: float
    w_tom: float
    loss_aversion: float  # Kahneman lambda (typical human baseline ~2.25)
    buy_threshold: float  # Net utility threshold for compensatory commitment


ARCHETYPE_COGNITIVE_PROFILES: dict[str, ArchetypeCognitiveProfile] = {
    "bargain_hunter": ArchetypeCognitiveProfile(0.14, 0.18, 0.16, 0.36, 0.16, 2.05, 0.24),
    "quality_skeptic": ArchetypeCognitiveProfile(0.16, 0.32, 0.26, 0.10, 0.16, 2.40, 0.28),
    "committee_deferrer": ArchetypeCognitiveProfile(0.18, 0.20, 0.28, 0.14, 0.20, 2.55, 0.30),
    "status_quo_loyalist": ArchetypeCognitiveProfile(0.22, 0.24, 0.26, 0.12, 0.16, 2.45, 0.30),
    "friendly_time_waster": ArchetypeCognitiveProfile(0.24, 0.22, 0.18, 0.18, 0.18, 2.15, 0.32),
    "hostile_cold_call": ArchetypeCognitiveProfile(0.20, 0.20, 0.24, 0.14, 0.22, 2.65, 0.32),
    "analytical_comparer": ArchetypeCognitiveProfile(0.16, 0.30, 0.22, 0.18, 0.14, 2.25, 0.27),
    "burned_past_buyer": ArchetypeCognitiveProfile(0.14, 0.18, 0.34, 0.10, 0.24, 2.85, 0.31),
    "urgent_switcher": ArchetypeCognitiveProfile(0.24, 0.34, 0.14, 0.14, 0.14, 1.55, 0.20),
    "unconvertible_already_enrolled": ArchetypeCognitiveProfile(0.20, 0.20, 0.25, 0.15, 0.20, 2.60, 0.99),
}
_DEFAULT_PROFILE = ArchetypeCognitiveProfile(0.18, 0.24, 0.22, 0.18, 0.18, 2.25, 0.26)


def get_cognitive_profile(archetype_key: str) -> ArchetypeCognitiveProfile:
    return ARCHETYPE_COGNITIVE_PROFILES.get((archetype_key or "").strip().lower(), _DEFAULT_PROFILE)


_COSTLY_HONESTY_RE = re.compile(
    r"\b(?:"
    r"honestly(?:,|\s+if|\s+our|\s+it|\s+we|\s+this)|"
    r"to\s+be\s+(?:completely\s+)?(?:honest|transparent|upfront|candid)|"
    r"one\s+(?:limitation|caveat|downside|catch|trade-?off)|"
    r"might\s+(?:be\s+overkill|not\s+be\s+(?:the\s+)?(?:right|best)\s+fit)|"
    r"if\s+you\s+(?:only\s+have|have\s+(?:under|fewer|less\s+than))|"
    r"we\s+(?:don'?t|do\s+not)\s+(?:do|offer|include|guarantee|support)\b|"
    r"isn'?t\s+(?:meant|built|ideal)\s+for|"
    r"no\s+need\s+to\s+(?:upgrade|switch|buy)|"
    r"sach\s+bata(?:un|o|u)|"
    r"saaf\s+bata(?:un|o|u)|"
    r"agar\s+aapki\s+(?:team|requirement|need)\s+chhoti"
    r")\b",
    re.I,
)
_MANIPULATIVE_SCARCITY_RE = re.compile(
    r"\b(?:"
    r"buy\s+right\s+now|pay\s+now|abhi\s+payment\s+karo|"
    r"expires?\s+in\s+\d+\s*(?:min|minute|hour)|last\s+chance|"
    r"100%\s+guarantee|guaranteed\s+(?:air|top\s+\d+|selection|success|results)|"
    r"pakka\s+selection\s+guarantee|stop\s+making\s+excuses"
    r")\b",
    re.I,
)
_EMPATHY_OR_PERMISSION_RE = re.compile(
    r"\b(?:understand|fair\s+point|makes\s+sense|no\s+rush|quick\s+question|"
    r"good\s+time|bad\s+time|busy|driving|parked|call\s+(?:you\s+)?back|"
    r"samajh|koi\s+baat\s+nahi|jaldi\s+se|baad\s+mein)\b",
    re.I,
)
_PRICE_MENTION_RE = re.compile(
    r"(?:₹|rs\.?\s*|inr\s*)\d|\b\d{1,3}\s*k\b|\b(?:price|pricing|fees?|cost|daam|keemat|discount)\b",
    re.I,
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _logit(p: float) -> float:
    p_c = _clamp(p, 0.01, 0.99)
    return math.log(p_c / (1.0 - p_c))


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _prospect_value(x: float, loss_aversion: float, alpha: float = 0.88) -> float:
    """Kahneman & Tversky asymmetric S-curve value function around status-quo reference 0."""
    if x >= 0:
        return math.pow(x, alpha)
    return -loss_aversion * math.pow(-x, alpha)


def detect_costly_honesty_signal(rep_text: str) -> bool:
    """Detect candid advisor honesty (admitting limits/fit boundaries) without manipulative scarcity."""
    text = (rep_text or "").strip()
    if len(text.split()) < 6:
        return False
    if _MANIPULATIVE_SCARCITY_RE.search(text):
        return False
    return bool(_COSTLY_HONESTY_RE.search(text))


def _bayesian_update(dim: BeliefDimension, evidence: float, obs_reliability: float) -> BeliefDimension:
    """Precision-weighted 1D Gaussian-style belief fusion (conjugate Kalman/Bayesian update)."""
    ev = _clamp(evidence, 0.0, 1.0)
    rel = _clamp(obs_reliability, 0.05, 0.90)
    prior_var = max(0.0025, dim.uncertainty * dim.uncertainty)
    obs_var = max(0.01, (1.0 - rel) * (1.0 - rel))
    kalman_gain = prior_var / (prior_var + obs_var)
    new_mean = _clamp(dim.mean + kalman_gain * (ev - dim.mean), 0.0, 1.0)
    new_var = (1.0 - kalman_gain) * prior_var
    return BeliefDimension(
        mean=round(new_mean, 4),
        uncertainty=round(_clamp(math.sqrt(max(0.0025, new_var)), 0.05, 0.95), 4),
    )


def update_cognitive_load(
    state: CustomerWorldState,
    *,
    situation: str | None = None,
    rep_text: str = "",
    observed_tags: list[str] | None = None,
) -> tuple[float, bool]:
    """Update Kahneman System-1/2 cognitive load and return (gain_multiplier, overloaded_monologue)."""
    psych = state.psych
    cog = psych.cognitive
    tags = set(observed_tags or [])
    words = len((rep_text or "").split())

    load = 0.22
    if situation == "driving":
        load += 0.44
    elif situation == "occupied":
        load += 0.34

    load += 0.14 * max(0, psych.conversational_friction)
    if psych.patience_score < 35:
        load += 0.22
    elif psych.patience_score < 50:
        load += 0.10

    if words >= 45:
        load += 0.18
    elif words >= 36:
        load += 0.10
    elif words > 0 and words <= 22:
        load -= 0.06

    if "acknowledged_emotion_with_empathy" in tags or _EMPATHY_OR_PERMISSION_RE.search(rep_text or ""):
        load -= 0.10
    if "pitched_features_without_listening" in tags:
        load += 0.12

    # Smooth inertia so load doesn't flicker wildly
    cog.cognitive_load = round(_clamp(0.45 * cog.cognitive_load + 0.55 * _clamp(load, 0.0, 1.0), 0.0, 1.0), 4)

    if cog.cognitive_load >= 0.62:
        cog.system_mode = "system1_overloaded"
    elif cog.cognitive_load < 0.38 and psych.trust_score >= 46:
        cog.system_mode = "system2_analytical"
    else:
        cog.system_mode = "system1_guarded"

    overloaded_monologue = (
        cog.system_mode == "system1_overloaded"
        and words >= 38
        and "acknowledged_emotion_with_empathy" not in tags
    )
    gain_multiplier = 0.35 if overloaded_monologue else (1.0 if cog.system_mode == "system2_analytical" else 0.85)
    return gain_multiplier, overloaded_monologue


def update_cognitive_beliefs(
    state: CustomerWorldState,
    *,
    observed_tags: list[str] | None = None,
    prism_scores: dict[str, float] | None = None,
    rep_text: str = "",
    rag_status: str | None = None,
    situation: str | None = None,
    ignored_buyer_question: int = 0,
    vocal_hesitation: float = 0.0,
) -> CustomerWorldState:
    """Fuse continuous Prism probabilities, discrete tags, ToM honesty, RAG, and load into beliefs."""
    psych = state.psych
    cog = psych.cognitive
    flags = psych.conviction_flags
    tags = set(observed_tags or [])
    probs = dict(prism_scores or {})

    # 1. Dual-process cognitive load & System-1 attenuation
    gain_mult, overloaded_monologue = update_cognitive_load(
        state, situation=situation, rep_text=rep_text, observed_tags=list(tags)
    )
    if overloaded_monologue:
        psych.patience_score = max(0, psych.patience_score - 4)

    # Helper to blend continuous Prism probability with discrete fallback
    def _signal_prob(key: str, default_when_tagged: float = 0.78) -> float | None:
        if key in probs:
            return _clamp(float(probs[key]), 0.0, 1.0)
        if key in tags:
            return default_when_tagged
        return None

    # 2. Bayesian POMDP belief updates across latent dimensions
    disc_p = _signal_prob("asked_relevant_discovery_question")
    if disc_p is not None and disc_p >= 0.32:
        evidence = _clamp(0.45 + disc_p * 0.50 * max(0.7, gain_mult), 0.0, 1.0)
        cog.need_alignment = _bayesian_update(cog.need_alignment, evidence, 0.25 + 0.45 * disc_p)

    emp_p = _signal_prob("acknowledged_emotion_with_empathy")
    if emp_p is not None and emp_p >= 0.32:
        cog.risk_safety = _bayesian_update(cog.risk_safety, 0.48 + emp_p * 0.36, 0.22 + 0.38 * emp_p)

    proof_p = _signal_prob("addressed_misconception_with_proof")
    if proof_p is not None and proof_p >= 0.30:
        eff_ev = _clamp(0.35 + (proof_p * 0.62) * gain_mult, 0.0, 1.0)
        cog.value_certainty = _bayesian_update(cog.value_certainty, eff_ev, (0.28 + 0.52 * proof_p) * max(0.55, gain_mult))

    val_p = _signal_prob("offered_risk_reversal_or_value_defense")
    if val_p is not None and val_p >= 0.30:
        eff_val = _clamp(0.38 + (val_p * 0.56) * gain_mult, 0.0, 1.0)
        cog.value_certainty = _bayesian_update(cog.value_certainty, eff_val, (0.24 + 0.44 * val_p) * max(0.55, gain_mult))
        cog.risk_safety = _bayesian_update(cog.risk_safety, eff_val, (0.28 + 0.48 * val_p) * max(0.55, gain_mult))
        cog.price_fairness = _bayesian_update(cog.price_fairness, 0.45 + val_p * 0.40 * gain_mult, 0.24 + 0.36 * val_p)

    # 3. RAG confirmation / contradiction & unlatching sticky booleans
    contradiction_hit = False
    if rag_status == "confirmed":
        cog.value_certainty = BeliefDimension(
            mean=round(_clamp(cog.value_certainty.mean + 0.14 * gain_mult, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.value_certainty.uncertainty * 0.68, 0.05, 0.95), 4),
        )
        cog.risk_safety = BeliefDimension(
            mean=round(_clamp(cog.risk_safety.mean + 0.12, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.risk_safety.uncertainty * 0.72, 0.05, 0.95), 4),
        )
    elif rag_status == "mismatch":
        contradiction_hit = True
        cog.value_certainty = BeliefDimension(
            mean=round(_clamp(cog.value_certainty.mean - 0.18, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.value_certainty.uncertainty + 0.20, 0.05, 0.95), 4),
        )
        cog.risk_safety = BeliefDimension(
            mean=round(_clamp(cog.risk_safety.mean - 0.22, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.risk_safety.uncertainty + 0.24, 0.05, 0.95), 4),
        )

    if "made_unverified_exaggerated_guarantee" in tags or _signal_prob("made_unverified_exaggerated_guarantee", 0.0) in (1.0,) or float(probs.get("made_unverified_exaggerated_guarantee", 0.0)) >= 0.60:
        contradiction_hit = True
        cog.risk_safety = BeliefDimension(
            mean=round(_clamp(cog.risk_safety.mean - 0.20, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.risk_safety.uncertainty + 0.22, 0.05, 0.95), 4),
        )
        cog.value_certainty = BeliefDimension(
            mean=round(_clamp(cog.value_certainty.mean - 0.15, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.value_certainty.uncertainty + 0.16, 0.05, 0.95), 4),
        )

    if ignored_buyer_question >= 2:
        cog.risk_safety = BeliefDimension(
            mean=round(_clamp(cog.risk_safety.mean - 0.10, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.risk_safety.uncertainty + 0.12, 0.05, 0.95), 4),
        )

    # Unlatch sticky ConvictionFlags when a contradiction or fake guarantee collapses posterior confidence
    if contradiction_hit:
        if cog.risk_safety.mean < 0.36 or cog.risk_safety.uncertainty > 0.62:
            flags.risk_addressed = False
        if cog.value_certainty.mean < 0.38 or cog.value_certainty.uncertainty > 0.60:
            flags.value_proven = False

    # 4. Vocal hesitation coupling (when trainee sounds shaky while quoting price)
    if vocal_hesitation > 0.55 and _PRICE_MENTION_RE.search(rep_text or ""):
        cog.price_fairness = BeliefDimension(
            mean=round(_clamp(cog.price_fairness.mean - 0.05, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.price_fairness.uncertainty + 0.08, 0.05, 0.95), 4),
        )

    # 5. Bayesian Theory of Mind (ToM) log-odds update over salesperson intent
    log_odds = _logit(cog.advisor_posterior)
    honesty_prob = float(probs.get("demonstrated_costly_honesty", 0.0))
    if "demonstrated_costly_honesty" in tags or honesty_prob >= 0.58 or detect_costly_honesty_signal(rep_text):
        log_odds += 1.05
        cog.costly_honesty_observed += 1
        cog.risk_safety = BeliefDimension(
            mean=round(_clamp(cog.risk_safety.mean + 0.10, 0.0, 1.0), 4),
            uncertainty=round(_clamp(cog.risk_safety.uncertainty * 0.80, 0.05, 0.95), 4),
        )
        if "demonstrated_costly_honesty" not in tags:
            # Small immediate trust reward when regex detects unambiguous costly honesty
            psych.trust_score = min(100, psych.trust_score + 5)

    if any(t in tags for t in ("acknowledged_emotion_with_empathy", "asked_relevant_discovery_question", "addressed_misconception_with_proof", "politely_qualified_out_unsuitable_lead")):
        log_odds += 0.35

    negative_tom_hits = sum(
        1
        for t in ("made_unverified_exaggerated_guarantee", "pushed_after_boundary_set", "sounded_condescending_or_argumentative")
        if t in tags
    )
    if negative_tom_hits:
        log_odds -= 1.25 * negative_tom_hits
    if rag_status == "mismatch":
        log_odds -= 1.15
    if _MANIPULATIVE_SCARCITY_RE.search(rep_text or "") and "pushed_after_boundary_set" not in tags and "made_unverified_exaggerated_guarantee" not in tags:
        log_odds -= 0.70

    cog.advisor_posterior = round(_clamp(_sigmoid(log_odds), 0.02, 0.98), 4)
    return state


def evaluate_cognitive_decision(
    state: CustomerWorldState,
    signals: SyncTurnSignals,
    effective_price: float,
    *,
    required_trust: int,
    required_value: int,
    risk_required: bool,
    price_fits: bool,
    authority_ok: bool,
    misconceptions_resolved: bool,
    turns_ok: bool,
) -> bool:
    """Compute Prospect-Theory MAUT utility, Peak-End memory, and realistic compensatory close gate."""
    psych = state.psych
    truth = state.truth
    price = state.price
    flags = psych.conviction_flags
    cog = psych.cognitive
    profile = get_cognitive_profile(psych.archetype_key)

    # Price fairness relative to comfortable_price & hard_budget_cap
    denom = max(1.0, price.product_selling_price)
    rel_price_gap = (price.comfortable_price - effective_price) / denom  # >0 good deal, <0 painful
    price_norm = _clamp(0.5 + rel_price_gap * 1.4, 0.0, 1.0)
    cog.price_fairness = BeliefDimension(
        mean=round(0.65 * cog.price_fairness.mean + 0.35 * price_norm, 4),
        uncertainty=cog.price_fairness.uncertainty,
    )

    # Centered attribute deviations around status-quo reference (0.50 = neutral)
    need_score = (cog.need_alignment.mean - 0.45) * 1.6
    value_score = (cog.value_certainty.mean - 0.45) * 1.6
    risk_score = (cog.risk_safety.mean - 0.45) * 1.5 - (cog.risk_safety.uncertainty * 0.45)
    price_score = (cog.price_fairness.mean - 0.48) * 1.5
    tom_score = (cog.advisor_posterior - 0.45) * 1.7

    # Asymmetric Kahneman Prospect Theory utility
    raw_utility = (
        profile.w_need * _prospect_value(_clamp(need_score, -1.0, 1.0), profile.loss_aversion)
        + profile.w_value * _prospect_value(_clamp(value_score, -1.0, 1.0), profile.loss_aversion)
        + profile.w_risk * _prospect_value(_clamp(risk_score, -1.0, 1.0), profile.loss_aversion)
        + profile.w_price * _prospect_value(_clamp(price_score, -1.0, 1.0), profile.loss_aversion)
        + profile.w_tom * _prospect_value(_clamp(tom_score, -1.0, 1.0), profile.loss_aversion)
    )

    # Unresolved misconceptions carry real downside loss pain scaled by loss aversion
    raw_utility -= min(0.65, len(truth.unresolved_misconceptions) * 0.14 * (profile.loss_aversion / 2.25))
    net_u = round(_clamp(raw_utility, -1.0, 1.0), 4)
    cog.net_utility = net_u

    # Peak-End Memory update
    cog.peak_utility = round(max(cog.peak_utility, net_u), 4)
    cog.trough_utility = round(min(cog.trough_utility, net_u), 4)
    extreme = cog.trough_utility if abs(cog.trough_utility) > abs(cog.peak_utility) else cog.peak_utility
    cog.peak_end_score = round(_clamp(0.5 * extreme + 0.5 * net_u, -1.0, 1.0), 4)

    # Drift-Diffusion evidence accumulation
    cog.decision_evidence = round(_clamp(cog.decision_evidence * 0.72 + net_u * 0.55, -2.0, 2.0), 4)

    # Non-compensatory real-world vetoes (real humans NEVER bypass these)
    if truth.convertibility == "unconvertible_bad_fit":
        return False
    if signals.ignored_buyer_question:
        return False
    if not price_fits or not authority_ok or not turns_ok or not flags.need_discovered:
        return False
    if cog.advisor_posterior < 0.18 or cog.risk_safety.uncertainty > 0.72:
        return False
    # Loss-aversion veto triggers when a buyer has active contradiction/manipulation evidence
    if net_u < -0.25 and (cog.advisor_posterior < 0.30 or cog.risk_safety.uncertainty >= 0.58):
        return False

    # Classic standard path (full ConvictionFlags + calibrated thresholds)
    risk_ok = (not risk_required) or flags.risk_addressed
    classic_unlock = (
        psych.trust_score >= required_trust
        and psych.perceived_value_score >= required_value
        and flags.value_proven
        and misconceptions_resolved
        and risk_ok
    )
    if classic_unlock:
        return True

    # Compensatory human trade-off path:
    # Strong ROI/value + high Trusted-Advisor credibility can compensate for a minor gap (e.g.,
    # urgent switcher buying slightly below rigid trust threshold or without a formal risk script)
    if (
        truth.convertibility == "convertible"
        and misconceptions_resolved
        and flags.value_proven
        and cog.advisor_posterior >= 0.62
        and cog.net_utility >= profile.buy_threshold
        and psych.trust_score >= max(54, required_trust - 6)
        and psych.perceived_value_score >= max(50, required_value - 6)
    ):
        return True

    return False
