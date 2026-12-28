"""Relative acoustic observations. No voiceprints or absolute pitch retained."""
import numpy as np

from app.engines.steadiness import evaluate_runs, highlights, phrase_events


def acoustic_profile(pcm: bytes, speech: np.ndarray | None = None, joins: tuple[int, ...] = (),
                     summary: dict | None = None) -> list[dict]:
    # 40 ms windows, 20 ms hop at 16 kHz. Bound FFT memory on long calls.
    x = np.frombuffer(pcm, dtype="<i2")
    frames = np.lib.stride_tricks.sliding_window_view(x, 640)[::320]
    levels, pitches = [], []
    lags = np.arange(40, 247)  # 65–400 Hz
    for offset in range(0, len(frames), 256):
        block = frames[offset:offset + 256].astype(float)
        block -= block.mean(axis=1, keepdims=True)
        energy = np.cumsum(block ** 2, axis=1)
        levels.append(np.sqrt(energy[:, -1] / 640))
        spectrum = np.fft.rfft(block, n=1024)
        corr = np.fft.irfft(np.abs(spectrum) ** 2, n=1024)[:, lags]
        norm = np.sqrt(energy[:, 639-lags] * np.maximum(0, energy[:, -1:] - energy[:, lags-1]))
        corr /= np.maximum(1, norm)
        # Prefer the first strong peak over its octave multiples.
        peaks = (corr[:, 1:-1] > corr[:, :-2]) & (corr[:, 1:-1] >= corr[:, 2:])
        strength = np.where(peaks, corr[:, 1:-1], 0)
        valid = strength >= np.maximum(.60, .90 * strength.max(axis=1, keepdims=True))
        pitches.append(np.where(valid.any(axis=1), 16000 / lags[valid.argmax(axis=1)+1], 0))

    rms = np.concatenate(levels)
    pitch = np.concatenate(pitches)
    active = rms > max(40, np.percentile(rms, 90) * .075)
    centers = np.arange(len(rms))*320 + 320
    turns = np.searchsorted(joins, centers, side="right")
    if speech is not None:
        active = speech[centers]
    points = np.flatnonzero(active)
    events = phrase_events(points, turns, rms)
    # Use robust levels relative to this recording, never raw pitch or loudness.
    reference = float(np.percentile(rms[points], 75)) if len(points) else 1.
    if summary is not None:
        summary.update(evaluate_runs(points, events))
        summary["speech_seconds"] = round(len(points)*.02, 2)
        summary["highlights"] = highlights(events)
    sections = np.array_split(np.arange(len(rms)), 3 if len(rms) >= 900 else 1)
    profile = []
    for idx in sections:
        voiced = pitch[idx][active[idx] & (pitch[idx] > 0)]
        if len(voiced) < 25:
            profile.append({"limited_voicing": True})
            continue
        median = np.median(voiced)
        voiced = voiced[(voiced > median * .57) & (voiced < median * 1.8)]
        if not len(voiced):
            profile.append({"limited_voicing": True})
            continue
        low, high = np.percentile(voiced, [10, 90])
        points = idx[active[idx]]
        # Split pause duration at display boundaries, but count each onset once.
        local = [e for e in events if idx[0] <= e[0] <= idx[-1]]
        paused = sum(max(0, min(b, int(idx[-1])+1)-max(a, int(idx[0]))) for a,b,_ in events)
        db = 20 * np.log10(np.maximum(1, rms[points]))
        # Only internal gaps count toward pause time.
        extra = {}
        if speech is not None:
            extra = {"speech_seconds": round(len(points)*.02, 2),
                     "level_span_db": round(float(np.percentile(db,90)-np.percentile(db,10)),1),
                     "pause_seconds": round(paused*.02,2)}
        profile.append({
            **extra,
            **evaluate_runs(points, local),
            "relative_level_db": round(float(np.percentile(db, 75)) -
                                       20*float(np.log10(max(1., reference))), 1),
            "pitch_span_semitones": round(float(12 * np.log2(high / low)), 1),
            "pause_fraction_percent": round(100 * paused / len(idx), 1),
            "pauses_over_300ms": len(local),
        })
    return profile
