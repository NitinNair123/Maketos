"""Empirical Calibration Extractor for PitchCraft (SalesSim AI).

Fetches bounded, PII-free samples from open human-to-human negotiation & sales datasets:
1. CraigslistBargains (CodaLab parsed.json) — price anchor ratios, deal ratios, walk-away rates
2. CaSiNo (kchawla123/casino via HF datasets-server) — strategy frequencies & satisfaction correlations
3. Sales Transcripts (gwenshap/sales-transcripts via HF datasets-server) — cadence & buyer friction patterns

Writes a compact, versioned calibration artifact to:
    backend/app/engines/calibration_profile.json
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import statistics
import urllib.parse
import urllib.request

USER_AGENT = "PitchCraft-Calib/1.0"
OUT_PATH = Path(__file__).resolve().parents[1] / "app" / "engines" / "calibration_profile.json"

CRAIGSLIST_VAL_URL = (
    "https://worksheets.codalab.org/rest/bundles/"
    "0x15c4160b43d44ee3a8386cca98da138c/contents/blob/parsed.json"
)


def _fetch_json(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * p))))
    return float(s[idx])


def extract_craigslist_bargains() -> dict:
    """Extract buyer anchor ratios, deal ratios, and walk-away rates from CraigslistBargains validation set."""
    try:
        data = _fetch_json(CRAIGSLIST_VAL_URL, timeout=18)
    except Exception as exc:
        print(f"[WARN] CraigslistBargains fetch failed ({exc}); using conservative documented priors.")
        return {
            "source": "stanfordnlp/craigslist_bargains (fallback prior)",
            "sample_count": 0,
            "available": False,
            "median_buyer_first_anchor_ratio": 0.75,
            "median_accepted_deal_ratio": 0.90,
            "walk_away_rate": 0.24,
            "median_turns_accepted": 8,
            "median_turns_rejected": 7,
        }

    anchor_ratios: list[float] = []
    accepted_ratios: list[float] = []
    turns_accepted: list[int] = []
    turns_rejected: list[int] = []
    total = 0
    accepted = 0
    rejected = 0

    for dlg in data if isinstance(data, list) else []:
        total += 1
        scenario = dlg.get("scenario") or {}
        kbs = scenario.get("kbs") or []
        list_price = None
        for kb in kbs:
            item = (kb or {}).get("item") or {}
            if item.get("Price"):
                try:
                    list_price = float(item["Price"])
                except Exception:
                    pass
                break
        if not list_price or list_price <= 0:
            continue

        events = dlg.get("events") or []
        buyer_first_offer = None
        final_price = None
        outcome = None
        turn_count = 0

        for ev in events:
            action = ev.get("action")
            agent = ev.get("agent")
            ev_data = ev.get("data")
            if action == "message":
                turn_count += 1
            elif action == "offer":
                if isinstance(ev_data, dict) and ev_data.get("price") is not None:
                    try:
                        p = float(ev_data["price"])
                    except Exception:
                        p = None
                    if p and p > 0:
                        final_price = p
                        if buyer_first_offer is None and agent == 1:
                            buyer_first_offer = p
            elif action == "accept":
                outcome = "accept"
            elif action == "reject":
                outcome = "reject"
            elif action == "quit":
                outcome = "quit"

        if buyer_first_offer is not None:
            ratio = buyer_first_offer / list_price
            if 0.1 <= ratio <= 1.5:
                anchor_ratios.append(ratio)

        if outcome == "accept":
            accepted += 1
            turns_accepted.append(turn_count)
            if final_price is not None:
                ratio = final_price / list_price
                if 0.1 <= ratio <= 1.5:
                    accepted_ratios.append(ratio)
        elif outcome in ("reject", "quit"):
            rejected += 1
            turns_rejected.append(turn_count)

    denom = max(1, accepted + rejected)
    result = {
        "source": "stanfordnlp/craigslist_bargains (validation)",
        "sample_count": total,
        "available": True,
        "median_buyer_first_anchor_ratio": round(statistics.median(anchor_ratios), 3) if anchor_ratios else 0.75,
        "p25_buyer_first_anchor_ratio": round(_percentile(anchor_ratios, 0.25), 3) if anchor_ratios else 0.62,
        "median_accepted_deal_ratio": round(statistics.median(accepted_ratios), 3) if accepted_ratios else 0.90,
        "walk_away_rate": round(rejected / denom, 3),
        "median_turns_accepted": int(round(statistics.median(turns_accepted))) if turns_accepted else 8,
        "median_turns_rejected": int(round(statistics.median(turns_rejected))) if turns_rejected else 7,
    }
    print(f"[OK] CraigslistBargains: {total} dialogues, deal_ratio={result['median_accepted_deal_ratio']}, walk_away={result['walk_away_rate']}")
    return result


def extract_casino() -> dict:
    """Extract negotiation strategy frequencies & satisfaction correlation from kchawla123/casino."""
    rows: list[dict] = []
    for offset in (0, 100):
        url = (
            "https://datasets-server.huggingface.co/rows"
            f"?dataset={urllib.parse.quote('kchawla123/casino')}&config=default&split=train"
            f"&offset={offset}&length=100"
        )
        try:
            payload = _fetch_json(url, timeout=15)
            rows.extend(r.get("row", {}) for r in payload.get("rows", []))
        except Exception as exc:
            print(f"[WARN] CaSiNo offset={offset} failed: {exc}")

    strategy_counts: Counter[str] = Counter()
    turn_counts: list[int] = []
    coop_sat: list[float] = []
    noncoop_sat: list[float] = []

    sat_map = {
        "extremely dissatisfied": 1,
        "slightly dissatisfied": 2,
        "undecided": 3,
        "slightly satisfied": 4,
        "extremely satisfied": 5,
    }

    for row in rows:
        logs = row.get("chat_logs") or []
        turn_counts.append(len(logs))
        anns = row.get("annotations") or []
        has_coop = False
        for ann in anns:
            if not isinstance(ann, list) or len(ann) < 2:
                continue
            tags = [t.strip().lower() for t in str(ann[1]).split(",") if t.strip()]
            for t in tags:
                strategy_counts[t] += 1
                if t in ("elicit-pref", "promote-coordination", "vouch-fairness", "empathy"):
                    has_coop = True

        # Extract subjective satisfaction scores if present
        pinfo = row.get("participant_info") or {}
        for _, pdata in pinfo.items():
            if not isinstance(pdata, dict):
                continue
            outcomes = (pdata.get("outcomes") or {}) if isinstance(pdata.get("outcomes"), dict) else {}
            raw_sat = outcomes.get("satisfaction")
            if isinstance(raw_sat, str) and raw_sat.strip().lower() in sat_map:
                score = sat_map[raw_sat.strip().lower()]
                if has_coop:
                    coop_sat.append(score)
                else:
                    noncoop_sat.append(score)

    top_strats = dict(strategy_counts.most_common(10))
    coop_avg = round(statistics.mean(coop_sat), 2) if coop_sat else None
    noncoop_avg = round(statistics.mean(noncoop_sat), 2) if noncoop_sat else None
    result = {
        "source": "kchawla123/casino",
        "sample_count": len(rows),
        "available": len(rows) > 0,
        "median_turns": int(round(statistics.median(turn_counts))) if turn_counts else 12,
        "top_strategies": top_strats,
        "cooperative_avg_satisfaction": coop_avg,
        "non_cooperative_avg_satisfaction": noncoop_avg,
    }
    print(f"[OK] CaSiNo: {len(rows)} dialogues, median_turns={result['median_turns']}, top_strats={list(top_strats.keys())[:5]}")
    return result


_TURN_RE = re.compile(r"\*\*(Sales\s*Rep|Representative|Agent|Customer|Prospect|Buyer|Client)\*\*\s*:\s*", re.I)


def extract_sales_transcripts() -> dict:
    """Extract rep/customer turn word counts and real friction patterns from gwenshap/sales-transcripts."""
    rows: list[dict] = []
    for offset in (0, 100):
        url = (
            "https://datasets-server.huggingface.co/rows"
            f"?dataset={urllib.parse.quote('gwenshap/sales-transcripts')}&config=default&split=train"
            f"&offset={offset}&length=100"
        )
        try:
            payload = _fetch_json(url, timeout=15)
            rows.extend(r.get("row", {}) for r in payload.get("rows", []))
        except Exception as exc:
            print(f"[WARN] gwenshap/sales-transcripts offset={offset} failed: {exc}")

    rep_words: list[int] = []
    cust_words: list[int] = []
    friction_counts: Counter[str] = Counter()

    friction_patterns = {
        "budget_price": re.compile(r"\b(budget|expensive|price|cost|discount|afford|cheaper)\b", re.I),
        "timing_busy": re.compile(r"\b(busy|no time|meeting|later|next week|call back|rush)\b", re.I),
        "authority_committee": re.compile(r"\b(boss|manager|team|spouse|wife|husband|partner|approve|committee|board)\b", re.I),
        "status_quo": re.compile(r"\b(already have|already using|current|works fine|happy with|switch)\b", re.I),
        "competitor": re.compile(r"\b(competitor|alternative|other vendor|comparing|quote|options)\b", re.I),
        "trust_proof": re.compile(r"\b(proof|guarantee|case study|reference|review|refund|trial|trust)\b", re.I),
    }

    for row in rows:
        text = str(row.get("text") or "")
        parts = _TURN_RE.split(text)
        # parts alternates: [pre, speaker1, body1, speaker2, body2, ...]
        for i in range(1, len(parts) - 1, 2):
            speaker = parts[i].strip().lower()
            body = re.sub(r"\s+", " ", parts[i + 1]).strip()
            if not body:
                continue
            wc = len(body.split())
            if wc <= 0 or wc > 400:
                continue
            if any(k in speaker for k in ("sales", "rep", "agent")):
                rep_words.append(wc)
            else:
                cust_words.append(wc)
                for fkey, pat in friction_patterns.items():
                    if pat.search(body):
                        friction_counts[fkey] += 1

    med_rep = int(round(statistics.median(rep_words))) if rep_words else 28
    p90_rep = int(round(_percentile([float(w) for w in rep_words], 0.90))) if rep_words else 65
    med_cust = int(round(statistics.median(cust_words))) if cust_words else 20
    recommended_monologue = max(50, min(85, p90_rep))

    result = {
        "source": "gwenshap/sales-transcripts",
        "sample_count": len(rows),
        "available": len(rows) > 0,
        "rep_turns_analyzed": len(rep_words),
        "customer_turns_analyzed": len(cust_words),
        "median_rep_words": med_rep,
        "p90_rep_words": p90_rep,
        "median_customer_words": med_cust,
        "recommended_monologue_word_threshold": recommended_monologue,
        "friction_theme_counts": dict(friction_counts.most_common()),
    }
    print(
        f"[OK] sales-transcripts: {len(rows)} docs, rep_med={med_rep}w, rep_p90={p90_rep}w, "
        f"cust_med={med_cust}w, monologue_thresh={recommended_monologue}w"
    )
    return result


# Grounded, language-clean friction anchors per archetype (English-only vs Hinglish/Indian phone cadence)
ARCHETYPE_FRICTION_ANCHORS: dict[str, dict[str, list[str]]] = {
    "bargain_hunter": {
        "en": [
            "Look, that's above what I was planning—what's your real bottom line?",
            "Another option quoted me less; why would I pay full price here?",
        ],
        "hi": [
            "Rate thoda zyada lag raha hai—market mein saste options mil rahe hain.",
            "Seedha best price bataiye, warna main doosra option dekh lunga.",
        ],
    },
    "quality_skeptic": {
        "en": [
            "Sounds polished, but what concrete proof backs that up after I pay?",
            "I've heard similar pitches before—walk me through how support actually works.",
        ],
        "hi": [
            "Sunne mein toh accha hai, par payment ke baad real support ka proof kya hai?",
            "Claims sab karte hain—concrete result ya demo dikha sakte hain?",
        ],
    },
    "burned_past_buyer": {
        "en": [
            "I got burned by a promise like this last time—is that in writing?",
            "If this doesn't deliver, what's the exact refund or exit clause?",
        ],
        "hi": [
            "Pichli baar bhi aisa hi bola tha, baad mein koi response nahi aaya—written terms kya hain?",
            "Agar kaam nahi kiya toh refund ya exit policy clearly bataiye.",
        ],
    },
    "busy_impatient_pro": {
        "en": [
            "I'm heading into a meeting—give me the bottom line in one sentence.",
            "Skip the intro, what's the price and what makes this worth my time?",
        ],
        "hi": [
            "Main meeting mein jaa raha hoon—seedha point aur price bataiye.",
            "Zyada lamba mat kijiye, 30 second mein batao main kyun loon.",
        ],
    },
    "committee_deferrer": {
        "en": [
            "I can't sign off on my own—send a clean summary I can share with them.",
            "Before we talk payment, my partner needs to see the exact numbers.",
        ],
        "hi": [
            "Main akele final nahi kar sakta—pehle ghar/team mein discuss karna padega.",
            "Ek short summary WhatsApp pe bhej dijiye, unko dikha ke batata hoon.",
        ],
    },
    "status_quo_loyalist": {
        "en": [
            "Our current setup isn't perfect, but it works—why go through the hassle of switching?",
            "Switching costs time we don't have right now.",
        ],
        "hi": [
            "Jo abhi chal raha hai woh kaam chala raha hai—naya shift karne ka jhanjhat kyun lein?",
            "Abhi koi urgent problem nahi hai, zarurat hogi toh dekhenge.",
        ],
    },
    "friendly_time_waster": {
        "en": [
            "Oh yeah, that sounds lovely—just email me the brochure and I'll look next month.",
            "I like the idea, I'm just not in a rush to decide this week.",
        ],
        "hi": [
            "Haan haan, sunne mein badhiya lag raha hai—details bhej dijiye, aaram se dekhte hain.",
            "Abhi jaldi nahi hai, next month tak plan karunga.",
        ],
    },
    "hostile_cold_call": {
        "en": [
            "Wait—who gave you my number, and why are you calling me right now?",
            "Make it quick, I get five of these calls a day.",
        ],
        "hi": [
            "Ek minute—mera number kahan se mila? Roz aise calls aate rehte hain.",
            "Seedha kaam ki baat kijiye, mujhe abhi bilkul time nahi hai.",
        ],
    },
    "analytical_comparer": {
        "en": [
            "How does this compare side by side with the cheaper plan on response time and SLA?",
            "Give me the exact numbers, not general claims.",
        ],
        "hi": [
            "Doosre option ke saath exact comparison bataiye—response time aur SLA mein kya farq hai?",
            "General baat chhodiye, actual numbers ya breakdown dijiye.",
        ],
    },
    "unconvertible_already_enrolled": {
        "en": [
            "I appreciate the call, though I already paid elsewhere recently and I'm settled.",
            "I'm not shopping around right now, thanks.",
        ],
        "hi": [
            "Thanks call ke liye, par maine already kahin aur join kar liya hai aur abhi satisfied hoon.",
            "Filhaal switch karne ka koi plan nahi hai.",
        ],
    },
}


def main() -> None:
    print("=== PitchCraft Empirical Calibration Extractor ===")
    cg = extract_craigslist_bargains()
    casino = extract_casino()
    sales = extract_sales_transcripts()

    profile = {
        "profile_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_sources": [
            {
                "name": cg["source"],
                "sample_count": cg["sample_count"],
                "available": cg["available"],
            },
            {
                "name": casino["source"],
                "sample_count": casino["sample_count"],
                "available": casino["available"],
            },
            {
                "name": sales["source"],
                "sample_count": sales["sample_count"],
                "available": sales["available"],
            },
        ],
        "price_benchmarks": {
            "median_buyer_first_anchor_ratio": cg["median_buyer_first_anchor_ratio"],
            "p25_buyer_first_anchor_ratio": cg.get("p25_buyer_first_anchor_ratio", 0.62),
            "median_accepted_deal_ratio": cg["median_accepted_deal_ratio"],
            "walk_away_rate": cg["walk_away_rate"],
            "median_turns_accepted": cg["median_turns_accepted"],
            "median_turns_rejected": cg["median_turns_rejected"],
        },
        "cadence_benchmarks": {
            "median_rep_words": sales["median_rep_words"],
            "p90_rep_words": sales["p90_rep_words"],
            "median_customer_words": sales["median_customer_words"],
            "recommended_monologue_word_threshold": sales["recommended_monologue_word_threshold"],
            "friction_theme_counts": sales["friction_theme_counts"],
        },
        "strategy_correlations": {
            "median_turns": casino["median_turns"],
            "top_strategies": casino["top_strategies"],
            "cooperative_avg_satisfaction": casino["cooperative_avg_satisfaction"],
            "non_cooperative_avg_satisfaction": casino["non_cooperative_avg_satisfaction"],
        },
        "archetype_friction_anchors": ARCHETYPE_FRICTION_ANCHORS,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[DONE] Wrote calibration profile to {OUT_PATH}")


if __name__ == "__main__":
    main()
