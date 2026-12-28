"""Audio and transcript disfluency feedback and within-account, same-mode comparisons."""
import re
from statistics import median
from unicodedata import category, normalize

from sqlalchemy import select
from app.models.entities import CoachingDebrief, SimulationSession

CUES = {
    "english": "um, uh, erm",
    "hinglish": "umm, uh, matlab, woh",
    "hindi": "उम्, अं, मतलब, वो",
    "tamil": "ம், அம், அதாவது",
    "telugu": "ఉమ్, ఆ, అంటే",
    "kannada": "ಉಮ್, ಅಂ, ಅಂದರೆ",
    "bengali": "উম, ইয়ে, মানে",
    "marathi": "अं, उम्, म्हणजे",
    "gujarati": "ઉમ, અં, એટલે",
    "malayalam": "ഉം, അം, അതായത്",
    "punjabi": "ਉਮ, ਅੰ, ਮਤਲਬ",
    "odia": "ଉମ୍, ଆ, ମାନେ",
}
KINDS = ("fillers", "repetitions", "restarts")
DRILLS = {
    "fillers": "Try a silent beat before the next point instead of filling the gap.",
    "repetitions": "Practise the opening words of each point once, then finish the thought.",
    "restarts": "Rehearse one short sentence per idea. Pause before moving to the next one.",
}


# Only flag repeated sentence starters, avoiding productive reduplication
# (e.g. "very very", "धीरे धीरे"). Keep combining marks in Indic scripts.
STARTERS = {
    "english": "i we you they", "hinglish": "main mai hum aap मैं हम आप",
    "hindi": "मैं हम आप main hum aap", "tamil": "நான் நாம் நாங்கள் நீங்கள் naan",
    "telugu": "నేను మేము మీరు nenu", "kannada": "ನಾನು ನಾವು ನೀವು naanu",
    "bengali": "আমি আমরা আপনি ami", "marathi": "मी आम्ही तुम्ही",
    "gujarati": "હું અમે તમે", "malayalam": "ഞാൻ ഞങ്ങൾ നിങ്ങൾ njan",
    "punjabi": "ਮੈਂ ਅਸੀਂ ਤੁਸੀਂ", "odia": "ମୁଁ ଆମେ ଆପଣ",
}


def repeated_starts(turns, language):
    allowed = set((STARTERS[language] + " " + STARTERS["english"]).split())
    hits = []
    for turn in turns:
        # Only server-transcribed trainee turns. Never scan typed messages or buyer text.
        if turn.speaker != "trainee" or not turn.stt_latency_ms:
            continue
        text = normalize("NFC", turn.transcript.casefold())
        for sentence in re.split(r"[.!?।॥;\n]+", text):
            words = "".join(c if category(c)[0] in "LM" else " " for c in sentence).split()
            for i, word in enumerate(words):
                if word not in allowed or (i and words[i-1] == word):
                    continue
                if any(words[i:i+n] == words[i+n:i+2*n] for n in (1, 2, 3)):
                    hits.append(turn.turn_index)
                    break
            else:
                continue
            break
    return hits[:5]


def instructions(language, joins):
    boundaries = [round(frame/16000, 2) for frame in joins]
    return f"""
After rating modulation, listen separately for possible disfluencies in {language}.
Report three integer counts per interval. Fillers are audible hesitation sounds
or words used solely to hold the floor. Possible cues include {CUES[language]}.
These examples may be normal words. Require audible evidence of hesitation.
Repetitions are immediate unintended repeats of a syllable, word or phrase.
Listen for repeated starts including pronouns such as {STARTERS[language]}.
Count a run once, even when a filler comes just before it. A restart requires
a different replacement phrase after abandoning a partial thought. A repeated
word or a gap alone is never a restart. Do not infer events from these examples.
Assign each event to only one category at its onset. Ignore emphasis, normal
reduplication, acknowledgements, accent, code-switching, translations, silence,
and natural discourse markers. Do not count clipped words at mic joins
(sample seconds {boundaries}). Use zero when uncertain or limited voicing.
"""


def summarize(parts, language):
    usable = [p for p in parts if not p.get("limited_voicing")]
    if not usable or any(any(k not in p for k in KINDS) for p in usable):
        return None
    duration = sum(p["end_s"]-p["start_s"] for p in usable)
    if duration <= 0:
        return None
    counts = {k: sum(p[k] for p in usable) for k in KINDS}
    total = sum(counts.values())
    return {**counts, "language": language, "version": 1, "seconds": round(duration, 1),
            "per_minute": round(total * 60 / duration, 1),
            "drill": DRILLS[max(counts, key=counts.get)] if total else None}


async def baseline(db, session, rating):
    """Exclude retries, other speakers, short samples and incompatible rubrics."""
    flow = rating["fluency"]
    if session.is_practice_branch or session.channel_type != "voice" or flow["seconds"] < 30:
        return None
    voice = CoachingDebrief.report_json["delivery"]
    history = voice["fluency"]
    query = (select(voice["confidence"].as_integer(), voice["modulation"].as_integer(),
                    history["per_minute"].as_float())
             .join_from(CoachingDebrief, SimulationSession,
                        SimulationSession.id == CoachingDebrief.session_id)
             .where(SimulationSession.user_id == session.user_id,
                    SimulationSession.id != session.id,
                    SimulationSession.ended_at <= session.created_at,
                    SimulationSession.status == "completed",
                    SimulationSession.channel_type == "voice",
                    SimulationSession.recording_consent_granted.is_(True),
                    SimulationSession.is_practice_branch.is_(False),
                    voice["status"].as_string() == "rated",
                    voice["confidence_method"].as_string() == rating["confidence_method"],
                    voice["detector"].as_string() == rating["detector"],
                    history["language"].as_string() == flow["language"],
                    history["version"].as_integer() == flow["version"],
                    history["seconds"].as_float() >= 30)
             .order_by(SimulationSession.ended_at.desc(), SimulationSession.id.desc()).limit(10))
    rows = [row for row in (await db.execute(query)).all()
            if all(isinstance(x, (int, float)) for x in row)]
    result = {"calls": len(rows)}
    if len(rows) >= 3:
        for i, key in enumerate(("confidence", "modulation", "per_minute")):
            typical = round(median(row[i] for row in rows), 1)
            current = flow[key] if key == "per_minute" else rating[key]
            result[key] = {"median": typical, "change": round(current - typical, 1)}
    return result
