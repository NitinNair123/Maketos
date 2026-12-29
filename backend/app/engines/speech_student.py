"""CPU-only 10-language neural acoustic check (mid-phrase breaks & trailing fades).

Distilled from Meta XLS-R 300M (Apache 2.0) on actor-disjoint SUBESCO (Bengali)
and Google FLEURS (10 Indian languages, CC BY 4.0). No raw audio is persisted.
Outputs measure acoustic discontinuities and similarity to acted speech only —
never internal confidence, real emotion, mental state, or hiring suitability.
"""
from __future__ import annotations

import hashlib
import logging
from functools import lru_cache
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

MODEL = Path(__file__).resolve().parents[2] / "models" / "speech-student-v1.onnx"
META = Path(__file__).resolve().parents[2] / "models" / "speech-student-v1.json"
SHA256 = "7aaede079d7a14fe78d645e2910e5be6c13bb55a9e98c5a0a171c5a8046f59d4"
LABELS = ("ANGRY", "DISGUST", "FEAR", "HAPPY", "NEUTRAL", "SAD", "SURPRISE")
WINDOW_SAMPLES = 64000  # 4.0 s @ 16 kHz
MIN_WINDOW_SAMPLES = 32000  # 2.0 s @ 16 kHz
MIN_ACTIVE_SPEECH_SAMPLES = 16000  # 1.0 s voiced speech per 4 s window
MAX_WINDOWS = 60  # 240 s cap


@lru_cache(maxsize=1)
def _mel_filterbank() -> tuple[np.ndarray, np.ndarray]:
    window = np.hanning(800).astype(np.float64)
    edges = 700.0 * (np.exp(np.linspace(np.log1p(60.0 / 700.0), np.log1p(7600.0 / 700.0), 66)) - 1.0)
    hz = np.fft.rfftfreq(1024, 1.0 / 16000.0)[None, :]
    a, b, c = (v[:, None] for v in (edges[:-2], edges[1:-1], edges[2:]))
    filters = np.maximum(0.0, np.minimum((hz - a) / (b - a), (c - hz) / (c - b)))
    return window, filters


@lru_cache(maxsize=1)
def student_session():
    import onnxruntime as rt

    data = MODEL.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Speech student model checksum mismatch")
    options = rt.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return rt.InferenceSession(data, sess_options=options, providers=["CPUExecutionProvider"])


def logmel_features(wave: np.ndarray) -> np.ndarray:
    """4 s of mono 16 kHz float audio -> (64, 198) float32 log-mel features."""
    x = np.asarray(wave, dtype=np.float32)
    if x.shape != (WINDOW_SAMPLES,) or not np.isfinite(x).all():
        raise ValueError("Need 64000 finite samples")
    x = x - x.mean()
    x = x / max(1e-6, float(np.max(np.abs(x))))
    window, filters = _mel_filterbank()
    frames = np.lib.stride_tricks.sliding_window_view(x, 800)[::320]
    power = np.abs(np.fft.rfft(frames * window, n=1024)) ** 2
    mel = filters @ power.T
    denom = max(1e-10, float(mel.max()))
    return (np.clip(10.0 * np.log10(np.maximum(mel, 1e-10) / denom), -75.0, 0.0) / 37.5 + 1.0).astype("float32")


def _sigmoid(value: float) -> float:
    return float(1.0 / (1.0 + np.exp(-np.clip(value, -30.0, 30.0))))


def _decode_logits(logits: np.ndarray) -> dict:
    z = np.asarray(logits, dtype=np.float64)
    shifted = z[:7] - float(z[:7].max())
    exp_z = np.exp(shifted)
    probs = exp_z / float(exp_z.sum())
    return {
        "gap_risk": round(_sigmoid(float(z[7])), 4),
        "fade_risk": round(_sigmoid(float(z[8])), 4),
        "vocal_variation": round(float(1.0 - probs[4]) * 100.0, 1),
        "acted_similarity": {label: round(float(p), 4) for label, p in zip(LABELS, probs)},
    }


def score_window(wave_4s: np.ndarray) -> dict:
    """Run CPU ONNX inference on one 4-second mono 16 kHz waveform."""
    feats = logmel_features(wave_4s)
    logits = student_session().run(None, {"logmel": feats[None]})[0][0]
    return _decode_logits(logits)


def section_student_metrics(windows: list[dict], start_s: float, end_s: float) -> dict:
    """Aggregate window-level break/fade cues overlapping a display interval."""
    hits = [w for w in windows if w["end_s"] > start_s and w["start_s"] < end_s]
    if not hits:
        return {}
    return {
        "student_gap_risk": round(float(np.mean([w["gap_risk"] for w in hits])), 3),
        "student_fade_risk": round(float(np.mean([w["fade_risk"] for w in hits])), 3),
    }


def analyze_student_windows(
    pcm: bytes,
    speech: np.ndarray | None = None,
    joins: tuple[int, ...] = (),
) -> dict | None:
    """Score non-overlapping 4s windows strictly inside single-turn boundaries."""
    if not MODEL.exists():
        logger.warning("Speech student model missing at %s", MODEL)
        return None
    samples = np.frombuffer(pcm, dtype="<i2")
    total = len(samples)
    if total < MIN_WINDOW_SAMPLES:
        return None

    starts_ends: list[tuple[int, int]] = []
    pos = 0
    for j in joins:
        if pos < j <= total:
            starts_ends.append((pos, j))
            pos = j
    if pos < total:
        starts_ends.append((pos, total))

    feats_list: list[np.ndarray] = []
    meta_list: list[tuple[float, float]] = []
    for seg_start, seg_end in starts_ends:
        if seg_end - seg_start < MIN_WINDOW_SAMPLES:
            continue
        for offset in range(seg_start, seg_end, WINDOW_SAMPLES):
            if len(feats_list) >= MAX_WINDOWS:
                break
            win_end = min(seg_end, offset + WINDOW_SAMPLES)
            win_len = win_end - offset
            if win_len < MIN_WINDOW_SAMPLES:
                continue
            if speech is not None and int(np.sum(speech[offset:win_end])) < MIN_ACTIVE_SPEECH_SAMPLES:
                continue
            raw = samples[offset:win_end].astype(np.float32) / 32768.0
            if float(np.std(raw)) < 1e-4:
                continue
            if win_len < WINDOW_SAMPLES:
                raw = np.pad(raw, (0, WINDOW_SAMPLES - win_len))
            feats_list.append(logmel_features(raw))
            meta_list.append((round(offset / 16000.0, 2), round(win_end / 16000.0, 2)))
        if len(feats_list) >= MAX_WINDOWS:
            break

    if not feats_list:
        return None

    try:
        sess = student_session()
        outputs = [sess.run(None, {"logmel": feats[None]})[0][0] for feats in feats_list]
    except Exception:
        logger.warning("Speech student ONNX inference unavailable", exc_info=True)
        return None

    windows: list[dict] = []
    for (start_s, end_s), row in zip(meta_list, outputs):
        decoded = _decode_logits(row)
        windows.append({"start_s": start_s, "end_s": end_s, **decoded})

    gap_vals = [w["gap_risk"] for w in windows]
    fade_vals = [w["fade_risk"] for w in windows]
    var_vals = [w["vocal_variation"] for w in windows]
    max_gap_win = max(windows, key=lambda w: w["gap_risk"])
    max_fade_win = max(windows, key=lambda w: w["fade_risk"])
    return {
        "summary": {
            "model": "speech-student-v1-onnx",
            "windows": len(windows),
            "mean_gap_risk": round(float(np.mean(gap_vals)), 3),
            "max_gap_risk": round(float(max_gap_win["gap_risk"]), 3),
            "max_gap_at_s": max_gap_win["start_s"],
            "mean_fade_risk": round(float(np.mean(fade_vals)), 3),
            "max_fade_risk": round(float(max_fade_win["fade_risk"]), 3),
            "max_fade_at_s": max_fade_win["start_s"],
            "vocal_variation_index": round(float(np.mean(var_vals)), 1),
            "acted_reference_only": True,
        },
        "windows": windows,
    }
