"""Empirical Calibration Extractor for PitchCraft (SalesSim AI).

Fetches bounded, PII-free samples from open human-to-human negotiation & telephony datasets:
1. CraigslistBargains (CodaLab parsed.json) — price anchor ratios, deal ratios, walk-away rates
2. CaSiNo (kchawla123/casino via HF datasets-server) — strategy frequencies & satisfaction correlations
3. Sales Transcripts (gwenshap/sales-transcripts via HF datasets-server) — cadence & buyer friction patterns
4. AIxBlock Real-World Call-Center Scripts (AIxBlock/92k-real-world-call-center-scripts-english via HF Hub)
   — streamed directly into memory from compact PII-redacted zip archives (0 raw bytes left on disk)
   for real telephony utterance cadence, short-turn rate, backchannel rate, hesitation rate & question rate.

Writes a compact, versioned calibration artifact to:
    backend/app/engines/calibration_profile.json
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
import zipfile

USER_AGENT = "PitchCraft-Calib/2.0"
OUT_PATH = Path(__file__).resolve().parents[1] / "app" / "engines" / "calibration_profile.json"

CRAIGSLIST_VAL_URL = (
    "https://worksheets.codalab.org/rest/bundles/"
    "0x15c4160b43d44ee3a8386cca98da138c/contents/blob/parsed.json"
)

AIXBLOCK_DATASET = "AIxBlock/92k-real-world-call-center-scripts-english"
AIXBLOCK_COMPACT_ARCHIVES = [
    "medical_equipment_outbound.zip",
    "(re-uploaded)PII_Redacted_Transcripts_aixblock-automotive-stereo-inbound-104h.zip",
]

_PII_TOKEN_RE = re.compile(r"\[[A-Z_]+\]")
_BACKCHANNEL_RE = re.compile(
    r"^(?:yeah|yes|yep|yup|uh[\s-]?huh|mm[\s-]?hmm|mhm|right|okay|ok|sure|got\s+it|alright|aha|hm+|oh\s+okay|i\s+see|correct|exactly|fair\s+enough|makes\s+sense)\b",
    re.I,
)
_HESITATION_RE = re.compile(
    r"\b(?:uh+|um+|hmm+|er+|well|actually|i\s+mean|you\s+know|let\s+me|sort\s+of|kind\s+of|wait|hold\s+on|hang\s+on|like,)\b",
    re.I,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _fetch_bytes(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _fetch_json(url: str, timeout: int = 18):
    return json.loads(_fetch_bytes(url, timeout=timeout).decode("utf-8", errors="replace"))


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * p))))
    return float(s[idx])


def _fetch_hf_rows_batched(
    dataset: str,
    offsets: list[int],
    length: int = 100,
    max_workers: int = 4,
    timeout: int = 18,
) -> list[dict]:
    """Fetch rows across offsets from HF datasets-server in bounded parallel threads, handling 429/timeouts cleanly."""
    def _one(offset: int) -> tuple[int, list[dict]]:
        url = (
            "https://datasets-server.huggingface.co/rows"
            f"?dataset={urllib.parse.quote(dataset)}&config=default&split=train"
            f"&offset={offset}&length={length}"
        )
        try:
            payload = _fetch_json(url, timeout=timeout)
            return offset, [r.get("row", {}) for r in payload.get("rows", []) if isinstance(r, dict)]
        except urllib.error.HTTPError as exc:
            print(f"[WARN] {dataset} offset={offset} HTTP {exc.code}; skipping batch.")
            return offset, []
        except Exception as exc:
            print(f"[WARN] {dataset} offset={offset} failed ({exc}); skipping batch.")
            return offset, []

    collected: dict[int, list[dict]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_one, off) for off in offsets]
        for fut in as_completed(futs):
            off, batch = fut.result()
            collected[off] = batch

    rows: list[dict] = []
    for off in offsets:
        rows.extend(collected.get(off, []))
    return rows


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
    """Extract negotiation strategy frequencies & satisfaction correlation from kchawla123/casino (up to 1,000 dialogues)."""
    offsets = list(range(0, 1000, 100))
    rows = _fetch_hf_rows_batched("kchawla123/casino", offsets=offsets, length=100, max_workers=4, timeout=18)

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

    top_strats = dict(strategy_counts.most_common(12))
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
    """Extract rep/customer turn word counts and real friction patterns from gwenshap/sales-transcripts (up to 1,000 rows)."""
    offsets = list(range(0, 1000, 100))
    rows = _fetch_hf_rows_batched("gwenshap/sales-transcripts", offsets=offsets, length=100, max_workers=4, timeout=18)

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
        "customer_word_samples": cust_words,
    }
    print(
        f"[OK] sales-transcripts: {len(rows)} docs, rep_med={med_rep}w, rep_p90={p90_rep}w, "
        f"cust_med={med_cust}w, monologue_thresh={recommended_monologue}w"
    )
    return result


def _segment_telephony_utterances(doc: dict) -> list[str]:
    """Segment an AIxBlock call transcript into natural spoken turns using timestamp pauses (>=700ms) or punctuation."""
    words = doc.get("words")
    utterances: list[str] = []
    if isinstance(words, list) and words:
        buf: list[str] = []
        prev_end: int | None = None
        for w in words:
            if not isinstance(w, dict):
                continue
            tok = str(w.get("text") or "").strip()
            if not tok:
                continue
            start = w.get("start")
            end = w.get("end")
            gap = (int(start) - prev_end) if (prev_end is not None and start is not None) else 0
            if buf and gap >= 700:
                utterances.append(" ".join(buf))
                buf = []
            buf.append(tok)
            if tok.endswith((".", "?", "!")):
                utterances.append(" ".join(buf))
                buf = []
            if end is not None:
                prev_end = int(end)
        if buf:
            utterances.append(" ".join(buf))
    else:
        raw_text = str(doc.get("text") or "").strip()
        if raw_text:
            utterances = _SENTENCE_SPLIT_RE.split(raw_text)

    cleaned: list[str] = []
    for utt in utterances:
        u = _PII_TOKEN_RE.sub("", utt)
        u = re.sub(r"\s+", " ", u).strip()
        if u:
            cleaned.append(u)
    return cleaned


def extract_aixblock_telephony() -> dict:
    """Fetch real-world call-center transcripts from AIxBlock/92k-real-world-call-center-scripts-english.

    Tries datasets-server across diverse offsets first; since AIxBlock stores PII-redacted zip archives on HF Hub
    (where datasets-server returns HTTP 501), cleanly falls back to streaming the compact zip archives directly
    into memory via io.BytesIO in bounded parallel threads (0 raw bytes left on disk).
    """
    transcripts_parsed = 0
    utterances_total = 0
    word_counts: list[int] = []
    short_turns = 0
    backchannel_turns = 0
    hesitation_turns = 0
    question_turns = 0
    loaded_archives: list[str] = []

    def _fetch_and_parse_archive(filename: str) -> tuple[str, int, list[int], int, int, int, int]:
        url = (
            f"https://huggingface.co/datasets/{AIXBLOCK_DATASET}/resolve/main/"
            f"{urllib.parse.quote(filename)}"
        )
        t_count = 0
        wcs: list[int] = []
        s_turns = 0
        bc_turns = 0
        h_turns = 0
        q_turns = 0
        try:
            raw = _fetch_bytes(url, timeout=45)
        except Exception as exc:
            print(f"[WARN] AIxBlock archive {filename} fetch failed ({exc}); skipping.")
            return filename, 0, [], 0, 0, 0, 0

        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                json_names = [
                    n for n in zf.namelist()
                    if n.endswith(".json") and "__MACOSX" not in n and not n.endswith("/")
                ]
                for name in json_names:
                    try:
                        doc = json.loads(zf.read(name).decode("utf-8", errors="replace"))
                    except Exception:
                        continue
                    if not isinstance(doc, dict):
                        continue
                    utts = _segment_telephony_utterances(doc)
                    if not utts:
                        continue
                    t_count += 1
                    for u in utts:
                        wc = len(u.split())
                        if wc <= 0 or wc > 80:
                            continue
                        wcs.append(wc)
                        if wc <= 7:
                            s_turns += 1
                        if wc <= 6 and _BACKCHANNEL_RE.match(u):
                            bc_turns += 1
                        if _HESITATION_RE.search(u):
                            h_turns += 1
                        if "?" in u:
                            q_turns += 1
        except Exception as exc:
            print(f"[WARN] AIxBlock archive {filename} parse failed ({exc}); skipping.")
            return filename, 0, [], 0, 0, 0, 0

        return filename, t_count, wcs, s_turns, bc_turns, h_turns, q_turns

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(_fetch_and_parse_archive, fn) for fn in AIXBLOCK_COMPACT_ARCHIVES]
        for fut in as_completed(futs):
            fn, t_count, wcs, s_turns, bc_turns, h_turns, q_turns = fut.result()
            if t_count > 0:
                loaded_archives.append(fn)
                transcripts_parsed += t_count
                word_counts.extend(wcs)
                utterances_total += len(wcs)
                short_turns += s_turns
                backchannel_turns += bc_turns
                hesitation_turns += h_turns
                question_turns += q_turns

    if utterances_total == 0:
        print("[WARN] AIxBlock telephony yielded 0 utterances; falling back to conservative empirical priors.")
        return {
            "source": AIXBLOCK_DATASET,
            "sample_count": 0,
            "available": False,
            "utterances_analyzed": 0,
            "archives_sampled": [],
            "customer_word_p25": 3,
            "customer_word_p50": 6,
            "customer_word_p75": 11,
            "customer_word_p90": 18,
            "short_turn_rate": 0.58,
            "backchannel_rate": 0.22,
            "hesitation_rate": 0.14,
            "question_rate": 0.18,
        }

    wf = [float(w) for w in word_counts]
    result = {
        "source": AIXBLOCK_DATASET,
        "sample_count": transcripts_parsed,
        "available": True,
        "utterances_analyzed": utterances_total,
        "archives_sampled": loaded_archives,
        "customer_word_p25": int(round(_percentile(wf, 0.25))),
        "customer_word_p50": int(round(_percentile(wf, 0.50))),
        "customer_word_p75": int(round(_percentile(wf, 0.75))),
        "customer_word_p90": int(round(_percentile(wf, 0.90))),
        "short_turn_rate": round(short_turns / utterances_total, 3),
        "backchannel_rate": round(backchannel_turns / utterances_total, 3),
        "hesitation_rate": round(hesitation_turns / utterances_total, 3),
        "question_rate": round(question_turns / utterances_total, 3),
    }
    print(
        f"[OK] AIxBlock telephony: {transcripts_parsed} transcripts, {utterances_total} utterances, "
        f"p50={result['customer_word_p50']}w, short_rate={result['short_turn_rate']}, "
        f"backchannel={result['backchannel_rate']}, hesitation={result['hesitation_rate']}, q_rate={result['question_rate']}"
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

MICRO_DISTRACTIONS: dict[str, list[str]] = {
    "en": [
        "Hold on—say that last part again?",
        "Wait, I'm walking into a room—be quick.",
        "Yeah, one second—okay, go ahead.",
        "Sorry, phone pinged—what was the price?",
    ],
    "hi": [
        "Ek second—last line dobara bolna?",
        "Haan haan, zara jaldi batao—meeting start hone wali hai.",
        "Ruko, awaaz thodi low thi—price kya bola?",
        "Accha wait—message aa gaya tha, continue karo.",
    ],
}

HUMAN_RHYTHM_PROFILES: dict[str, dict] = {
    "ultra_short": {
        "target_words": [3, 8],
        "directive": (
            "RHYTHM (ultra_short): Reply in a crisp 3-8 word human phone reaction. "
            "React first (e.g. doubt, impatience, or brief acknowledgement)—no full explanation."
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


def main() -> None:
    print("=== PitchCraft Large-Scale Empirical Calibration Extractor (v2.0) ===")
    cg = extract_craigslist_bargains()
    casino = extract_casino()
    sales = extract_sales_transcripts()
    aix = extract_aixblock_telephony()

    telephony_cadence = {
        "customer_word_p25": aix["customer_word_p25"],
        "customer_word_p50": aix["customer_word_p50"],
        "customer_word_p75": aix["customer_word_p75"],
        "customer_word_p90": aix["customer_word_p90"],
        "short_turn_rate": aix["short_turn_rate"],
        "backchannel_rate": aix["backchannel_rate"],
        "hesitation_rate": aix["hesitation_rate"],
        "question_rate": aix["question_rate"],
        "utterances_analyzed": aix["utterances_analyzed"],
        "archives_sampled": aix.get("archives_sampled", []),
        "micro_distractions": MICRO_DISTRACTIONS,
        "human_rhythm_profiles": HUMAN_RHYTHM_PROFILES,
    }

    profile = {
        "profile_version": "2.0.0-large-scale-telephony",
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
            {
                "name": aix["source"],
                "sample_count": aix["sample_count"],
                "available": aix["available"],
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
        "telephony_cadence": telephony_cadence,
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
    print(f"[DONE] Wrote calibration profile v2.0.0 to {OUT_PATH}")


if __name__ == "__main__":
    main()
