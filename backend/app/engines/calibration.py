"""Empirical Calibration Profile Loader for PitchCraft.

Reads `calibration_profile.json` once and exposes:
- `get_monologue_word_threshold()`: empirically grounded rep turn word threshold (bounded 50..85)
- `get_friction_anchors(archetype_key, language_style)`: language-safe spoken deflection anchors
- `get_telephony_cadence()`: empirical telephony cadence benchmarks (word percentiles, short/backchannel/hesitation rates)
- `pick_turn_rhythm_directive(turn_index, emotion, verbosity, language_style)`: deterministic natural human rhythm selector
- `get_calibration_summary()`: metadata for observability & tests
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

_PROFILE_PATH = Path(__file__).resolve().parent / "calibration_profile.json"

_DEFAULT_ANCHORS = {
    "en": [
        "Sounds decent on paper, though what concrete proof backs that up?",
        "Why should I switch or pay now instead of thinking about it?",
    ],
    "hi": [
        "Sunne mein toh theek hai, par payment ke baad real proof kya hai?",
        "Abhi jaldi nahi hai, pehle clear terms bataiye.",
    ],
}

_DEFAULT_RHYTHM_PROFILES = {
    "ultra_short": {
        "target_words": [3, 8],
        "directive": (
            "RHYTHM (ultra_short): Reply in a crisp 3-8 word human phone reaction. "
            "React first (doubt, impatience, or brief acknowledgement)—no full explanation."
        ),
    },
    "natural_fragment": {
        "target_words": [6, 13],
        "directive": (
            "RHYTHM (natural_fragment): Use a realistic 6-13 word spoken fragment with a natural pause or "
            "mid-thought self-correction using '—' or '...'. Sound unscripted, never polished."
        ),
    },
    "probing_pushback": {
        "target_words": [14, 22],
        "directive": (
            "RHYTHM (probing_pushback): Take 14-22 words to push back sharply on one specific claim, "
            "asking one pointed follow-up question. Never summarize their pitch back to them."
        ),
    },
}

_DEFAULT_TELEPHONY_CADENCE = {
    "customer_word_p25": 3,
    "customer_word_p50": 6,
    "customer_word_p75": 11,
    "customer_word_p90": 18,
    "short_turn_rate": 0.58,
    "backchannel_rate": 0.22,
    "hesitation_rate": 0.14,
    "question_rate": 0.18,
    "micro_distractions": {
        "en": [
            "Hold on—say that last part again?",
            "Wait, I'm walking into a room—be quick.",
        ],
        "hi": [
            "Ek second—last line dobara bolna?",
            "Haan haan, zara jaldi batao—meeting start hone wali hai.",
        ],
    },
    "human_rhythm_profiles": _DEFAULT_RHYTHM_PROFILES,
}


@lru_cache(maxsize=1)
def get_calibration_profile() -> dict:
    try:
        if _PROFILE_PATH.exists():
            data = json.loads(_PROFILE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {
        "profile_version": "default-fallback",
        "dataset_sources": [],
        "price_benchmarks": {
            "median_buyer_first_anchor_ratio": 0.75,
            "median_accepted_deal_ratio": 0.85,
            "walk_away_rate": 0.18,
        },
        "cadence_benchmarks": {
            "median_rep_words": 30,
            "p90_rep_words": 50,
            "median_customer_words": 18,
            "recommended_monologue_word_threshold": 55,
        },
        "telephony_cadence": _DEFAULT_TELEPHONY_CADENCE,
        "archetype_friction_anchors": {},
    }


def get_monologue_word_threshold() -> int:
    """Return empirically grounded rep monologue word limit, safely clamped to [50, 85]."""
    profile = get_calibration_profile()
    cadence = profile.get("cadence_benchmarks") if isinstance(profile.get("cadence_benchmarks"), dict) else {}
    raw = cadence.get("recommended_monologue_word_threshold", 65)
    try:
        val = int(raw)
    except Exception:
        val = 65
    return max(50, min(85, val))


def get_telephony_cadence() -> dict:
    """Return empirical telephony cadence benchmarks with safe defaults."""
    profile = get_calibration_profile()
    raw = profile.get("telephony_cadence")
    if not isinstance(raw, dict):
        return dict(_DEFAULT_TELEPHONY_CADENCE)
    merged = dict(_DEFAULT_TELEPHONY_CADENCE)
    merged.update(raw)
    if not isinstance(merged.get("human_rhythm_profiles"), dict):
        merged["human_rhythm_profiles"] = dict(_DEFAULT_RHYTHM_PROFILES)
    return merged


def pick_turn_rhythm_directive(
    turn_index: int = 0,
    emotion: str = "neutral",
    verbosity: str = "moderate",
    language_style: str = "hinglish",
) -> str:
    """Deterministically select a natural spoken phone rhythm profile per turn.

    Uses the empirical `short_turn_rate` from `telephony_cadence` so turns alternate organically
    between crisp 3-8 word reactions, natural fragments with '—' / self-corrections, and occasional
    14-22 word pushbacks. Stays crisp when irritated, impatient, frustrated, or done.
    """
    cadence = get_telephony_cadence()
    profiles = cadence.get("human_rhythm_profiles") or _DEFAULT_RHYTHM_PROFILES
    try:
        short_rate = float(cadence.get("short_turn_rate", 0.58))
    except Exception:
        short_rate = 0.58

    emo = (emotion or "").strip().lower()
    verb = (verbosity or "moderate").strip().lower()
    lang = (language_style or "hinglish").strip().lower()
    is_hi = lang in ("hinglish", "hindi")
    idx = max(0, int(turn_index or 0))

    # Irritated / impatient / ending calls always stay razor crisp like real phone buyers
    if any(k in emo for k in ("irritated", "impatient", "frustrated", "hostile", "angry", "done", "hanging")):
        profile_key = "ultra_short" if idx % 3 != 2 else "natural_fragment"
    elif verb == "blunt_short":
        cycle = ("ultra_short", "ultra_short", "natural_fragment", "ultra_short", "probing_pushback")
        profile_key = cycle[idx % len(cycle)]
    elif verb == "talkative":
        cycle = ("natural_fragment", "probing_pushback", "ultra_short", "probing_pushback", "natural_fragment")
        profile_key = cycle[idx % len(cycle)]
    else:
        # Scale ultra_short frequency smoothly using empirical short_turn_rate
        if short_rate >= 0.55:
            cycle = (
                "ultra_short",
                "natural_fragment",
                "ultra_short",
                "probing_pushback",
                "ultra_short",
                "natural_fragment",
                "probing_pushback",
            )
        else:
            cycle = ("ultra_short", "natural_fragment", "probing_pushback", "natural_fragment", "ultra_short")
        profile_key = cycle[idx % len(cycle)]

    entry = profiles.get(profile_key) or _DEFAULT_RHYTHM_PROFILES[profile_key]
    directive = str(entry.get("directive") or _DEFAULT_RHYTHM_PROFILES[profile_key]["directive"]).strip()

    # Occasionally weave in a subtle, language-safe phone micro-distraction cue
    micros = cadence.get("micro_distractions")
    if isinstance(micros, dict) and idx >= 3 and idx % 7 == 0 and "ultra_short" == profile_key:
        bucket = "hi" if is_hi else "en"
        options = micros.get(bucket) or []
        if options:
            cue = str(options[(idx // 7) % len(options)]).strip()
            if cue:
                directive += f' Optional natural micro-beat if it fits: "{cue}"'
    return directive


def get_friction_anchors(archetype_key: str, language_style: str) -> list[str]:
    """Return 2 language-safe spoken buyer deflection phrases for the given archetype."""
    lang = (language_style or "hinglish").strip().lower()
    # Strict language safety: only Hinglish/Hindi get Romanized Hindi anchors; English & regional Indic get English tone cues
    bucket = "hi" if lang in ("hinglish", "hindi") else "en"
    profile = get_calibration_profile()
    by_arch = (
        profile.get("archetype_friction_anchors")
        if isinstance(profile.get("archetype_friction_anchors"), dict)
        else {}
    )
    arch_entry = by_arch.get(archetype_key) if isinstance(by_arch.get(archetype_key), dict) else _DEFAULT_ANCHORS
    anchors = arch_entry.get(bucket) or _DEFAULT_ANCHORS[bucket]
    return [str(a).strip() for a in anchors if str(a).strip()][:2]


def get_calibration_summary() -> dict:
    profile = get_calibration_profile()
    return {
        "profile_version": profile.get("profile_version", "unknown"),
        "dataset_sources": profile.get("dataset_sources", []),
        "price_benchmarks": profile.get("price_benchmarks", {}),
        "cadence_benchmarks": profile.get("cadence_benchmarks", {}),
        "telephony_cadence": get_telephony_cadence(),
        "strategy_correlations": profile.get("strategy_correlations", {}),
    }
