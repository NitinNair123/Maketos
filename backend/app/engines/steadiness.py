"""Pitch-independent coaching proxy for audible steadiness, not a mental state."""
import numpy as np


def continuity(points, turns, rms):
    # 20 ms hops. Count only gaps with speech on both sides in the same turn.
    same = np.diff(turns[points]) == 0
    gaps = np.diff(points) - 1
    internal = (gaps >= 15) & same
    # Cap each gap at one second: one reflective pause shouldn't dominate.
    gap_frames = int(np.minimum(gaps[internal], 50).sum())
    burden = gap_frames / (len(points) + gap_frames)
    # Compare the last 300ms to the preceding 700ms of the same speech run.
    # Use an upper percentile so a single quiet consonant has little effect.
    drops = []
    splits = np.flatnonzero(internal | ~same) + 1
    for end, start in zip(splits, [0, *splits]):
        if not internal[end-1]:
            continue  # cuts at turn joins are not natural endings
        run = points[start:end]
        if run[-1] - run[0] < 49:
            continue
        tail = run[run > run[-1]-15]
        body = run[(run > run[-1]-50) & (run <= run[-1]-15)]
        if len(body) < 20 or len(tail) < 8:
            continue
        before, after = [max(1., np.percentile(rms[x], 75)) for x in (body, tail)]
        drops.append(20*np.log10(before/after))
    # Coaching anchors, not population norms. Allow natural breathing and
    # sentence-final decay. Require repeated evidence for either deduction.
    count = int(internal.sum())
    drop = round(float(np.median(drops)), 1) if len(drops) >= 3 else None
    repeated = min(1, max(0, count-1)/3)
    # Gentle slope for ordinary pauses, steeper for repeated long breaks.
    pause_cost = min(52, 60*burden + 120*max(0, burden-.12)) * repeated
    fade_cost = min(20, max(0, (drop or 0)-6)*2)
    # Shrink short sections toward a neutral score rather than rewarding silence.
    weight = min(1, len(points)/250)
    score = round(60 + weight*(35 - pause_cost - fade_cost))
    return {"confidence": score, "ending_drop_db": drop, "endings_measured": len(drops)}
