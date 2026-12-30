"""Cloudflare Workers AI Whisper STT Provider (Free Tier: 10,000 Neurons/day)."""

import base64
import time
from app.config import settings
from app.http_pool import get_shared_http_client
from app.voice.base import STTProvider, STTResult


class CloudflareWhisperSTTProvider(STTProvider):
    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "utterance.webm",
        language_hint: str = "hinglish",
    ) -> STTResult:
        account_id = settings.cloudflare_account_id.strip()
        api_token = settings.cloudflare_api_token.strip()
        if not account_id or not api_token:
            raise RuntimeError(
                "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are required for Cloudflare Whisper STT."
            )
        start = time.perf_counter()
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
            f"/ai/run/{settings.cloudflare_whisper_model}"
        )
        headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }
        body = {
            "audio": base64.b64encode(audio_bytes).decode("ascii"),
            "task": "transcribe",
            "vad_filter": True,
            "initial_prompt": (
                "Indian sales conversation in Hinglish, Hindi, and English. "
                "Terms: rupees, hazaar, lakh, EMI."
            ),
        }
        client = get_shared_http_client()
        resp = await client.post(url, headers=headers, json=body, timeout=20.0)
        resp.raise_for_status()
        data = resp.json()
        result = data.get("result") if isinstance(data, dict) else {}
        transcript = str((result or {}).get("text") or "").strip()
        return STTResult(
            transcript=transcript,
            provider="cloudflare_whisper",
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
