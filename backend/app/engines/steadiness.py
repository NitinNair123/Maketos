"""Measure speech continuity on one timeline. Frame centres are 20 ms apart."""
import numpy as np


def phrase_events(points, turns, rms):
    """Keep speech runs intact across display boundaries, never across mic joins."""
    gaps = np.diff(points) - 1
    same = np.diff(turns[points]) == 0
    breaks = (gaps >= 15) & same
    events = []
    start = 0
    for end in np.flatnonzero(breaks | ~same) + 1:
        run = points[start:end]
        start = end
        if not breaks[end-1]:
            continue
        tail = run[run > run[-1]-15]
        body = run[(run > run[-1]-50) & (run <= run[-1]-15)]
        drop = None
        if run[-1]-run[0] >= 49 and len(body) >= 20 and len(tail) >= 8:
            before, after = [max(1., np.percentile(rms[x], 75)) for x in (body, tail)]
            drop = round(float(20*np.log10(before/after)), 1)
        events.append((int(run[-1])+1, int(points[end]), drop))
    return events


def evaluate_runs(points, events):
    # One long thinking pause should not determine a score. Use only repeated
    # evidence, and limit how much a single gap can contribute.
    count = len(events)
    frames = sum(min(end-start, 50) for start, end, _ in events)
    burden = frames / max(1, len(points)+frames)
    drops = [drop for _, _, drop in events if drop is not None]
    drop = round(float(np.median(drops)), 1) if len(drops) >= 3 else None
    repeated = min(1, max(0, count-1)/3)
    pause_cost = min(52, 60*burden + 120*max(0, burden-.12)) * repeated
    fade_cost = min(20, max(0, (drop or 0)-6)*2)
    # Shrink short speech toward neutral. Do not reward added pauses simply
    # because they create measurable endings. Pitch, language,
    # absolute recording level and Gemini ratings are deliberately absent.
    # Require 15 seconds of actual speech for full weight.
    support = min(1, len(points)/750)
    score = round(60 + support*(35 - pause_cost - fade_cost))
    return {"confidence": score, "ending_drop_db": drop, "endings_measured": len(drops),
            "coverage": "limited" if len(points) < 400 else
                        "timing only" if drop is None else "timing and endings"}


def continuity(points, turns, rms):
    return evaluate_runs(points, phrase_events(points, turns, rms))


def highlights(events):
    # Bounded coaching evidence. Timestamps refer to the submitted sample.
    result = []
    if events:
        a, b, _ = max(events, key=lambda e: e[1]-e[0])
        result.append({"kind": "pause", "at": round(a*.02+.01, 2),
                       "seconds": round((b-a)*.02, 2)})
    fades = [e for e in events if e[2] is not None and e[2] > 6]
    if len(fades) >= 2:
        a, _, drop = max(fades, key=lambda e: e[2])
        result.append({"kind": "fade", "at": round(a*.02+.01, 2), "db": drop})
    return result
