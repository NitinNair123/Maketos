"""Sarvam AI STT (Saaras v4), TTS (Bulbul v4-flash + v3 fallback) & Translation (Mayura v1) Provider."""

import asyncio
from collections import OrderedDict
import logging
import re
import shutil
import time
import httpx
from app.config import settings
from app.engines.languages import get_language_spec
from app.http_pool import get_shared_http_client
from app.voice.base import STTProvider, STTResult, TTSProvider, TTSResult

logger = logging.getLogger(__name__)


def spoken_text(text: str, language_code: str) -> str:
    """Keep Bulbul from spelling the common Roman Hindi acknowledgment as initials."""
    if language_code == "hi-IN":
        return re.sub(r"^(\s*)[Hh]aan(?=\s|[,.?!।]|$)", r"\1हाँ", text)
    return text

# Valid classic speakers for bulbul:v3 fallback
_BULBUL_V3_SPEAKERS = {
    "shubh", "aditya", "ritu", "priya", "neha", "rahul", "pooja", "rohan",
    "simran", "kavya", "amit", "dev", "ishita", "shreya", "ratan", "varun",
    "manan", "sumit", "roopa", "kabir", "aayan", "ashutosh", "advait", "anand",
    "tanya", "tarun", "sunny", "mani", "gokul", "vijay", "shruti", "suhani",
    "mohit", "kavitha", "rehan", "soham", "rupali",
}

_BCP47_TO_V4_TAG = {
    "en-in": "en",
    "hi-in": "hi",
    "bn-in": "bn",
    "ta-in": "ta",
    "te-in": "te",
    "kn-in": "kn",
    "ml-in": "ml",
    "mr-in": "mr",
    "gu-in": "gu",
    "pa-in": "pa",
    "od-in": "od",
}


# Verified live bulbul:v4-flash persona speaker mappings (auto-falls back to bulbul:v3 for unmapped regional tags)
_V4_SPEAKER_MAP: dict[tuple[str, str], str] = {
    ("shubh", "en"): "shubh_en_ads",
    ("shubh", "hi"): "kabir_hi_conversational",
    ("aditya", "hi"): "aayan_hi_conversational",
    ("aditya", "en"): "dev_en_conversational",
    ("rohan", "hi"): "manan_hi_conversational",
    ("rohan", "en"): "rohan_en_recovery",
    ("kabir", "hi"): "kabir_hi_conversational",
    ("kabir", "en"): "dev_en_conversational",
    ("rahul", "hi"): "rahul_hi_conversational",
    ("priya", "hi"): "kavya_hi_conversational",
    ("priya", "en"): "simran_en_customer",
    ("ritu", "hi"): "kavya_hi_conversational",
    ("ritu", "en"): "ritu_en_edtech",
    ("kavya", "hi"): "kavya_hi_conversational",
    ("kavya", "en"): "ishita_en_customer",
    ("simran", "hi"): "kavya_hi_conversational",
    ("simran", "en"): "simran_en_customer",
    ("neha", "en"): "neha_en_customer",
    ("ishita", "en"): "ishita_en_customer",
    ("roopa", "bn"): "roopa_bn_conversational",
    ("roopa", "en"): "roopa_en_conversational",
}


_EMOTION_PROSODY_MAP: dict[str, dict[str, float]] = {
    "done_hanging_up": {"pace": 1.12, "temperature": 0.62, "pitch": -0.02, "loudness": 1.06},
    "frustrated_ready_to_end": {"pace": 1.11, "temperature": 0.64, "pitch": -0.01, "loudness": 1.07},
    "irritated_and_impatient": {"pace": 1.09, "temperature": 0.62, "pitch": 0.0, "loudness": 1.06},
    "mildly_annoyed": {"pace": 1.06, "temperature": 0.60, "pitch": 0.0, "loudness": 1.03},
    "suspicious_and_defensive": {"pace": 1.00, "temperature": 0.58, "pitch": -0.02, "loudness": 0.98},
    "skeptical_and_probing": {"pace": 1.02, "temperature": 0.58, "pitch": -0.01, "loudness": 0.99},
    "guarded_but_listening": {"pace": 1.03, "temperature": 0.58, "pitch": 0.0, "loudness": 1.00},
    "curious_and_warming_up": {"pace": 1.04, "temperature": 0.60, "pitch": 0.01, "loudness": 1.01},
    "interested_but_careful": {"pace": 1.03, "temperature": 0.61, "pitch": 0.01, "loudness": 1.02},
    "impressed_and_leaning_in": {"pace": 1.03, "temperature": 0.63, "pitch": 0.02, "loudness": 1.04},
    "convinced_and_engaged": {"pace": 1.04, "temperature": 0.66, "pitch": 0.02, "loudness": 1.05},
    "respectful_appreciative": {"pace": 1.02, "temperature": 0.60, "pitch": 0.01, "loudness": 1.00},
}


def emotion_to_bulbul_prosody(emotion: str) -> dict[str, float]:
    """Map customer emotional gradient (12 states) to expressive Sarvam Bulbul TTS prosody parameters."""
    em = (emotion or "guarded_but_listening").strip().lower()
    if em in _EMOTION_PROSODY_MAP:
        return dict(_EMOTION_PROSODY_MAP[em])
    if "hanging_up" in em:
        return dict(_EMOTION_PROSODY_MAP["done_hanging_up"])
    if "frustrated" in em:
        return dict(_EMOTION_PROSODY_MAP["frustrated_ready_to_end"])
    if any(k in em for k in ("irritated", "impatient", "rushed")):
        return dict(_EMOTION_PROSODY_MAP["irritated_and_impatient"])
    if "annoyed" in em:
        return dict(_EMOTION_PROSODY_MAP["mildly_annoyed"])
    if any(k in em for k in ("suspicious", "defensive")):
        return dict(_EMOTION_PROSODY_MAP["suspicious_and_defensive"])
    if "skeptical" in em:
        return dict(_EMOTION_PROSODY_MAP["skeptical_and_probing"])
    if any(k in em for k in ("convinced", "engaged")):
        return dict(_EMOTION_PROSODY_MAP["convinced_and_engaged"])
    if "impressed" in em:
        return dict(_EMOTION_PROSODY_MAP["impressed_and_leaning_in"])
    if "interested" in em:
        return dict(_EMOTION_PROSODY_MAP["interested_but_careful"])
    if "curious" in em or "warming" in em:
        return dict(_EMOTION_PROSODY_MAP["curious_and_warming_up"])
    if any(k in em for k in ("respectful", "appreciative")):
        return dict(_EMOTION_PROSODY_MAP["respectful_appreciative"])
    return dict(_EMOTION_PROSODY_MAP["guarded_but_listening"])


_CALM_OPENER_RE = re.compile(
    r"^\s*(?:sorry|hmm+|accha|achha|honestly|theek\s+hai|ok(?:ay)?|wait|dekhiye)\b",
    re.I,
)


def emotion_to_expressive_tags(emotion: str, allow_sound_tags: bool = True, text: str = "") -> str:
    """Map customer mood gradient to tone-aligned English emotion tags (never sigh or shout over calm openers)."""
    del allow_sound_tags  # Never inject [SIGH] pre-speech artifacts
    em = (emotion or "").strip().lower()
    if not em:
        return ""
    if any(k in em for k in ("hanging_up", "frustrated", "irritated", "impatient")):
        if text and _CALM_OPENER_RE.search(text):
            return ""
        return "<angry>"
    if "impressed" in em or "convinced" in em or "respectful" in em or "appreciative" in em:
        return "<happy>"
    return ""


def _to_v4_speaker(voice_id: str, language_code: str) -> str:
    """Map a base speaker name to a verified bulbul:v4-flash persona ID."""
    vid = (voice_id or "shubh").strip().lower()
    if "_" in vid:
        return vid
    tag = _BCP47_TO_V4_TAG.get((language_code or "hi-IN").lower(), "hi")
    if (vid, tag) in _V4_SPEAKER_MAP:
        return _V4_SPEAKER_MAP[(vid, tag)]
    if tag == "hi":
        return "kabir_hi_conversational"
    if tag == "en":
        return "simran_en_customer"
    if tag == "bn":
        return "roopa_bn_conversational"
    return f"{vid}_{tag}_conversational"


def _to_v3_speaker(voice_id: str) -> str:
    """Map any composite v4 speaker ID back to a valid bulbul:v3 classic speaker name."""
    vid = (voice_id or "shubh").strip().lower()
    base = vid.split("_", 1)[0]
    return base if base in _BULBUL_V3_SPEAKERS else "shubh"


def _chunk_text_for_translate(text: str, max_chars: int = 920) -> list[str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]
    chunks: list[str] = []
    current = ""
    for para in cleaned.split("\n"):
        if len(current) + len(para) + 1 <= max_chars:
            current = f"{current}\n{para}".strip() if current else para
        else:
            if current:
                chunks.append(current)
            if len(para) <= max_chars:
                current = para
            else:
                words = para.split(" ")
                part = ""
                for w in words:
                    if len(part) + len(w) + 1 <= max_chars:
                        part = f"{part} {w}".strip()
                    else:
                        if part:
                            chunks.append(part)
                        part = w[:max_chars]
                current = part
    if current:
        chunks.append(current)
    return chunks


_FFMPEG_SEMAPHORE = asyncio.Semaphore(3)
_FAILURE_COOLDOWN_SECONDS = 60.0
_tts_cooldowns: dict[tuple[str, str], float] = {}
_stt_keyterms_cooldown_until: float = 0.0

_TTS_CACHE_MAX_SIZE = 128
_TTS_CACHE_TTL_SECONDS = 900.0
_TTS_CACHE_MAX_TEXT_LEN = 180
_TTS_AUDIO_CACHE: OrderedDict[tuple, tuple[float, str, str, str]] = OrderedDict()


def clear_tts_audio_cache() -> None:
    """Clear the in-memory bounded LRU TTS audio cache."""
    _TTS_AUDIO_CACHE.clear()


async def _normalize_audio_for_sarvam(audio_bytes: bytes, filename: str) -> tuple[bytes, str, str]:
    """Normalize any browser audio container (WebM/MP4/OGG/WAV) into 16kHz mono PCM WAV for Sarvam STT."""
    if len(audio_bytes) >= 12 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        return audio_bytes, "utterance.wav", "audio/wav"

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin and audio_bytes:
        proc = None
        try:
            async with _FFMPEG_SEMAPHORE:
                proc = await asyncio.create_subprocess_exec(
                    ffmpeg_bin,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    "pipe:0",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-f",
                    "wav",
                    "pipe:1",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                try:
                    stdout, stderr = await asyncio.wait_for(proc.communicate(audio_bytes), timeout=8.0)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
                    logger.warning("ffmpeg transcode timed out after 8s; process killed")
                    stdout, stderr = b"", b""
                if proc.returncode == 0 and stdout:
                    return stdout, "utterance.wav", "audio/wav"
                if stderr:
                    logger.warning("ffmpeg transcode failed (rc=%s): %s", proc.returncode, stderr.decode("utf-8", "replace")[:200])
        except Exception as exc:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            logger.warning("ffmpeg transcode error: %s", exc)

    # Magic-byte fallback if ffmpeg is unavailable or fails
    if len(audio_bytes) >= 12 and b"ftyp" in audio_bytes[4:12]:
        return audio_bytes, "utterance.mp4", "audio/mp4"
    if len(audio_bytes) >= 4 and audio_bytes[:4] == b"OggS":
        return audio_bytes, "utterance.ogg", "audio/ogg"
    fname = filename or "utterance.webm"
    mime = "audio/wav" if fname.lower().endswith(".wav") else "audio/webm"
    return audio_bytes, fname, mime


class SarvamVoiceProvider(STTProvider, TTSProvider):
    BASE_URL = "https://api.sarvam.ai"

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str,
        language_hint: str = "hinglish",
        keyterms: list[str] | None = None,
    ) -> STTResult:
        global _stt_keyterms_cooldown_until
        start = time.perf_counter()
        spec = get_language_spec(language_hint)
        headers = {"api-subscription-key": settings.sarvam_api_key.strip()}
        norm_bytes, fname, mime = await _normalize_audio_for_sarvam(audio_bytes, filename or "utterance.webm")
        files = {"file": (fname, norm_bytes, mime)}
        clean_terms = [t.strip()[:40] for t in (keyterms or []) if t and t.strip()][:10]

        base_data = {
            "model": settings.sarvam_stt_model,
            "language_code": spec.bcp47,
            "mode": spec.stt_mode,
            "with_timestamps": "false",
        }
        client = get_shared_http_client()

        attempts: list[dict] = []
        if clean_terms and time.monotonic() >= _stt_keyterms_cooldown_until:
            with_terms = dict(base_data)
            with_terms["keyterms"] = ",".join(clean_terms)
            attempts.append(with_terms)
        attempts.append(base_data)
        if settings.sarvam_stt_model != "saaras:v3":
            attempts.append(
                {
                    "model": "saaras:v3",
                    "language_code": spec.bcp47,
                    "mode": spec.stt_mode,
                    "with_timestamps": "false",
                }
            )

        last_exc: Exception | None = None
        for idx, data in enumerate(attempts):
            try:
                resp = await client.post(
                    f"{self.BASE_URL}/speech-to-text",
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=15.0,
                )
                if resp.status_code in (400, 404, 422) and idx + 1 < len(attempts):
                    if "keyterms" in data:
                        _stt_keyterms_cooldown_until = time.monotonic() + _FAILURE_COOLDOWN_SECONDS
                    logger.info(
                        "Sarvam STT attempt %d (%s) returned %d: %s — retrying fallback",
                        idx + 1,
                        data.get("model"),
                        resp.status_code,
                        resp.text[:300],
                    )
                    continue
                if resp.status_code >= 400:
                    logger.warning(
                        "Sarvam STT error %d (%s, mime=%s, bytes=%d): %s",
                        resp.status_code,
                        data.get("model"),
                        mime,
                        len(norm_bytes),
                        resp.text[:300],
                    )
                resp.raise_for_status()
                payload = resp.json()
                transcript = (payload.get("transcript") or "").strip()
                return STTResult(
                    transcript=transcript,
                    provider="sarvam",
                    latency_ms=int((time.perf_counter() - start) * 1000),
                )
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response.status_code in (400, 404, 422) and idx + 1 < len(attempts):
                    if "keyterms" in data:
                        _stt_keyterms_cooldown_until = time.monotonic() + _FAILURE_COOLDOWN_SECONDS
                    continue
                raise
        raise last_exc or RuntimeError("Sarvam STT failed across all attempts")

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        language_code: str = "hi-IN",
        emotion: str = "guarded",
        tts_mode: str = "quality",
        allow_sound_tags: bool = True,
    ) -> TTSResult:
        start = time.perf_counter()
        prosody = emotion_to_bulbul_prosody(emotion)

        headers = {
            "api-subscription-key": settings.sarvam_api_key.strip(),
            "Content-Type": "application/json",
        }
        cleaned_input = re.sub(r"(?i)\[\s*sigh\s*\]|\(\s*sigh\s*\)", " ", text or "")
        cleaned_input = re.sub(r"^\s*(?:\.{2,}|…|\s)+", "", cleaned_input)
        cleaned_input = re.sub(r"\s{2,}", " ", cleaned_input).strip()
        target_lang = language_code or "hi-IN"
        snippet = spoken_text(cleaned_input[:500], target_lang)
        tts_mode_norm = (tts_mode or "quality").strip().lower()
        emotion_norm = (emotion or "guarded").strip().lower()
        normalized_text = re.sub(r"\s+", " ", snippet).strip().lower()
        client = get_shared_http_client()

        attempts: list[tuple[str, str, bool]] = []
        beta_model = (settings.sarvam_tts_beta_model or "").strip()
        primary_model = settings.sarvam_tts_model
        if beta_model and tts_mode_norm != "fast":
            attempts.append((beta_model, _to_v4_speaker(voice_id, target_lang), True))
        if primary_model.startswith("bulbul:v4"):
            attempts.append((primary_model, _to_v4_speaker(voice_id, target_lang), False))
            attempts.append(("bulbul:v3", _to_v3_speaker(voice_id), False))
        else:
            attempts.append((primary_model, _to_v3_speaker(voice_id), False))

        now_mono = time.monotonic()
        active_attempts = [
            a for a in attempts if now_mono >= _tts_cooldowns.get((a[0], a[1]), 0.0)
        ]
        if not active_attempts:
            active_attempts = attempts

        last_exc: Exception | None = None
        for idx, (model_name, speaker_id, is_beta) in enumerate(active_attempts):
            cache_key = (model_name, speaker_id, target_lang, emotion_norm, tts_mode_norm, normalized_text)
            if len(snippet) <= _TTS_CACHE_MAX_TEXT_LEN and cache_key in _TTS_AUDIO_CACHE:
                cached_ts, cached_b64, cached_mime, cached_speaker = _TTS_AUDIO_CACHE[cache_key]
                if time.monotonic() - cached_ts <= _TTS_CACHE_TTL_SECONDS:
                    _TTS_AUDIO_CACHE.move_to_end(cache_key)
                    return TTSResult(
                        audio_base64=cached_b64,
                        mime_type=cached_mime,
                        provider="sarvam",
                        voice_id=cached_speaker,
                        characters_billed=0,
                        latency_ms=0,
                        use_browser_speech_fallback=False,
                    )
                _TTS_AUDIO_CACHE.pop(cache_key, None)

            payload: dict = {
                "target_language_code": target_lang,
                "speaker": speaker_id,
                "pace": prosody["pace"],
                "pitch": prosody["pitch"],
                "loudness": prosody["loudness"],
                "speech_sample_rate": 22050,
                "model": model_name,
            }
            # Newest model generation takes a single `text` field with optional emotion/sound tags
            # (temperature & enable_preprocessing have no effect on it); earlier models take untagged `inputs`.
            if is_beta:
                beta_text = re.sub(r"\s*(?:\.{3,}|…)\s*", ", ", snippet)
                tag_prefix = emotion_to_expressive_tags(
                    emotion,
                    allow_sound_tags=allow_sound_tags,
                    text=beta_text,
                )
                if beta_text.strip() and tag_prefix:
                    max_body = max(1, 500 - len(tag_prefix))
                    tagged_text = f"{tag_prefix}{beta_text[:max_body]}"
                else:
                    tagged_text = beta_text[:500]
                payload["text"] = tagged_text
                payload["output_audio_codec"] = "mp3"
                req_timeout = 12.0
                out_mime = "audio/mpeg"
            else:
                payload["inputs"] = [snippet]
                payload["temperature"] = prosody["temperature"]
                payload["enable_preprocessing"] = True
                payload["output_audio_codec"] = "mp3"
                req_timeout = 15.0
                out_mime = "audio/mpeg"
            label = "latest-tts" if is_beta else model_name
            try:
                resp = await client.post(
                    f"{self.BASE_URL}/text-to-speech",
                    headers=headers,
                    json=payload,
                    timeout=req_timeout,
                )
                if resp.status_code in (400, 401, 403, 404, 422) and idx + 1 < len(active_attempts):
                    if resp.status_code in (400, 404, 422):
                        _tts_cooldowns[(model_name, speaker_id)] = time.monotonic() + _FAILURE_COOLDOWN_SECONDS
                    logger.info(
                        "Sarvam TTS %s (speaker=%s) returned %d; falling back to next model",
                        label,
                        speaker_id,
                        resp.status_code,
                    )
                    continue
                resp.raise_for_status()
                data = resp.json()
                warnings = data.get("warnings")
                if warnings:
                    logger.info(
                        "Sarvam TTS %s warnings (request_id=%s): %s",
                        label,
                        data.get("request_id"),
                        warnings,
                    )
                audios = data.get("audios") or []
                b64_audio = audios[0] if audios else None
                billed = len(payload["text"]) if is_beta else len(snippet)
                if b64_audio and len(snippet) <= _TTS_CACHE_MAX_TEXT_LEN:
                    _TTS_AUDIO_CACHE[cache_key] = (time.monotonic(), b64_audio, out_mime, speaker_id)
                    _TTS_AUDIO_CACHE.move_to_end(cache_key)
                    while len(_TTS_AUDIO_CACHE) > _TTS_CACHE_MAX_SIZE:
                        _TTS_AUDIO_CACHE.popitem(last=False)
                return TTSResult(
                    audio_base64=b64_audio,
                    mime_type=out_mime,
                    provider="sarvam",
                    voice_id=speaker_id,
                    characters_billed=billed,
                    latency_ms=int((time.perf_counter() - start) * 1000),
                    use_browser_speech_fallback=b64_audio is None,
                )
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response.status_code in (400, 401, 403, 404, 422) and idx + 1 < len(active_attempts):
                    if exc.response.status_code in (400, 404, 422):
                        _tts_cooldowns[(model_name, speaker_id)] = time.monotonic() + _FAILURE_COOLDOWN_SECONDS
                    continue
                if is_beta and idx + 1 < len(active_attempts):
                    continue
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_exc = exc
                if is_beta and idx + 1 < len(active_attempts):
                    continue
                raise
        raise last_exc or RuntimeError("Sarvam TTS failed across all attempts")

    async def translate(
        self,
        text: str,
        target_language_code: str,
        source_language_code: str = "auto",
        mode: str = "modern-colloquial",
    ) -> tuple[str, int]:
        """Translate text via Sarvam Mayura v1 (POST /translate), chunked safely below 1000 chars."""
        chunks = _chunk_text_for_translate(text)
        if not chunks:
            return "", 0
        headers = {
            "api-subscription-key": settings.sarvam_api_key.strip(),
            "Content-Type": "application/json",
        }
        client = get_shared_http_client()
        translated_parts: list[str] = []
        billed = 0

        for chunk in chunks:
            payload = {
                "input": chunk,
                "source_language_code": source_language_code,
                "target_language_code": target_language_code,
                "model": settings.sarvam_translate_model,
                "mode": mode,
            }
            resp = await client.post(
                f"{self.BASE_URL}/translate",
                headers=headers,
                json=payload,
                timeout=15.0,
            )
            resp.raise_for_status()
            data = resp.json()
            translated_parts.append((data.get("translated_text") or chunk).strip())
            billed += len(chunk)

        return "\n".join(translated_parts), billed
