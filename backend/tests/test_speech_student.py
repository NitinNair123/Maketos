"""Unit & regression tests for the pure-CPU 10-language ONNX speech student."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import wave

import numpy as np
import pytest

from app.engines import delivery
from app.engines.speech_student import (
    LABELS,
    META,
    MODEL,
    SHA256,
    WINDOW_SAMPLES,
    analyze_student_windows,
    logmel_features,
    score_window,
)


def _voiced_4s_wave(seed: int = 7) -> np.ndarray:
    """Deterministic 4 s speech-like harmonic waveform at 16 kHz."""
    rng = np.random.default_rng(seed)
    t = np.arange(WINDOW_SAMPLES, dtype=np.float32) / 16000.0
    f0 = 165.0 + 18.0 * np.sin(2.0 * np.pi * 1.4 * t)
    phase = 2.0 * np.pi * np.cumsum(f0) / 16000.0
    wave_sig = (
        0.55 * np.sin(phase)
        + 0.25 * np.sin(2.0 * phase)
        + 0.12 * np.sin(3.0 * phase)
        + 0.06 * np.sin(4.0 * phase)
    )
    envelope = 0.72 + 0.28 * np.sin(2.0 * np.pi * 4.2 * t)
    noise = rng.normal(0.0, 0.004, WINDOW_SAMPLES).astype(np.float32)
    return (0.45 * wave_sig * envelope + noise).astype(np.float32)


def _to_wav_b64(pcm: bytes) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, len(pcm) // 2, "NONE", ""))
        out.writeframes(pcm)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_model_checksum_and_metadata_attributions():
    assert MODEL.exists()
    assert META.exists()
    assert hashlib.sha256(MODEL.read_bytes()).hexdigest() == SHA256
    meta = json.loads(META.read_text(encoding="utf-8"))
    assert meta["sha256"] == SHA256
    assert tuple(meta["labels"]) == LABELS
    for key in ("SUBESCO", "FLEURS", "SpeechOcean762", "XLS-R-300M"):
        assert key in meta["attributions"]
    assert "CC BY 4.0" in meta["attributions"]["SUBESCO"]["license"]
    assert "Apache 2.0" in meta["attributions"]["XLS-R-300M"]["license"]
    for key in (
        "student_pilot_10_languages",
        "speechocean762_human_rated_english",
        "subesco_full_7000_bengali",
        "fleurs_hindi_wpm_pace",
    ):
        assert key in meta["benchmarks"]


def test_logmel_features_shape_bounds_and_validation():
    sig = _voiced_4s_wave()
    feats = logmel_features(sig)
    assert feats.shape == (64, 198)
    assert feats.dtype == np.float32
    assert np.isfinite(feats).all()
    assert float(feats.min()) >= -1.0001
    assert float(feats.max()) <= 1.0001

    with pytest.raises(ValueError):
        logmel_features(np.zeros(1000, dtype=np.float32))
    bad = sig.copy()
    bad[10] = np.nan
    with pytest.raises(ValueError):
        logmel_features(bad)


def test_onnx_paired_sensitivity_gap_and_fade():
    clean = _voiced_4s_wave(seed=11)

    # Inject a smooth 480 ms mid-phrase break during active speech.
    gap = clean.copy()
    pos = int(1.8 * 16000)
    gap_len = int(0.48 * 16000)
    ramp = 320
    gap[pos - ramp : pos] *= np.linspace(1.0, 0.0, ramp, dtype=np.float32)
    gap[pos : pos + gap_len] = 0.0
    gap[pos + gap_len : pos + gap_len + ramp] *= np.linspace(0.0, 1.0, ramp, dtype=np.float32)

    # Inject a -15 dB trailing phrase-end fade over the final 0.9 s.
    fade = clean.copy()
    start = int(3.1 * 16000)
    fade[start:] *= 10.0 ** (-np.linspace(0.0, 15.0, WINDOW_SAMPLES - start, dtype=np.float32) / 20.0)

    clean_out = score_window(clean)
    gap_out = score_window(gap)
    fade_out = score_window(fade)

    assert gap_out["gap_risk"] > clean_out["gap_risk"]
    assert fade_out["fade_risk"] > clean_out["fade_risk"]
    assert set(clean_out["acted_similarity"].keys()) == set(LABELS)


def test_windows_never_cross_mic_turn_joins():
    turn = (np.clip(_voiced_4s_wave(seed=21), -0.95, 0.95) * 32767.0).astype("<i2")
    pcm = np.concatenate([turn, turn]).tobytes()
    result = analyze_student_windows(pcm, joins=(WINDOW_SAMPLES,))
    assert result is not None
    assert result["summary"]["model"] == "speech-student-v1-onnx"
    assert result["summary"]["windows"] == 2
    assert [(w["start_s"], w["end_s"]) for w in result["windows"]] == [(0.0, 4.0), (4.0, 8.0)]
    for w in result["windows"]:
        assert not (w["start_s"] < 4.0 < w["end_s"])

    # Short turns split across a join that individually are < 2 s are skipped.
    short_pcm = np.concatenate([turn[:24000], turn[:24000], turn[:24000]]).tobytes()
    assert analyze_student_windows(short_pcm, joins=(24000, 48000)) is None


def test_delivery_measure_and_local_fallback_preserve_continuity_v2(monkeypatch):
    monkeypatch.setattr(delivery, "speech_mask", lambda pcm, joins: np.ones(len(pcm) // 2, dtype=bool))
    monkeypatch.setattr(delivery.settings, "gemini_api_key", "")

    turn = (np.clip(_voiced_4s_wave(seed=33), -0.95, 0.95) * 32767.0).astype("<i2")
    pcm = np.concatenate([turn, turn]).tobytes()

    # Disabled by default in production pending large-scale v3 training.
    assert delivery.settings.enable_speech_student_model is False
    summary_off: dict = {}
    profile_off, detector_off = delivery.measure(pcm, [WINDOW_SAMPLES], summary_off)
    assert detector_off == "silero-v6.3"
    assert "student_model" not in summary_off
    assert "student_gap_risk" not in profile_off[0]

    # When enabled via feature flag, attaches summary and per-section cues cleanly.
    monkeypatch.setattr(delivery.settings, "enable_speech_student_model", True)
    summary: dict = {}
    profile, detector = delivery.measure(pcm, [WINDOW_SAMPLES], summary)
    assert detector == "silero-v6.3"
    assert "student_model" in summary
    assert summary["student_model"]["windows"] == 2
    assert "student_gap_risk" in profile[0]
    assert "student_fade_risk" in profile[0]

    report = asyncio.run(
        delivery.review_delivery(
            delivery.DeliverySample(consent=True, wav=_to_wav_b64(pcm), joins=[WINDOW_SAMPLES])
        )
    )
    assert report["status"] == "local_only"
    assert report["observations"]["student_model"]["model"] == "speech-student-v1-onnx"

    # Graceful degradation when student model is unavailable.
    monkeypatch.setattr(delivery, "analyze_student_windows", lambda *a, **kw: None)
    summary2: dict = {}
    profile2, _ = delivery.measure(pcm, [WINDOW_SAMPLES], summary2)
    assert "student_model" not in summary2
    assert "student_gap_risk" not in profile2[0]
