"""Empirical Calibration Profile Loader for PitchCraft.

Reads `calibration_profile.json` once and exposes:
- `get_monologue_word_threshold()`: empirically grounded rep turn word threshold (bounded 50..85)
- `get_friction_anchors(archetype_key, language_style)`: language-safe spoken deflection anchors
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
        "strategy_correlations": profile.get("strategy_correlations", {}),
    }
