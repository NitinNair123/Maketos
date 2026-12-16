"""Dual-Provider Free-Tier LLM Router (Google Gemini Flash + Groq Llama 3.3) with Zero-Key Local Fallback."""

import asyncio
import hashlib
import json
import logging
import random
import re
import time
import httpx
from app.config import settings

logger = logging.getLogger(__name__)

_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
_LIST_PRICE_RE = re.compile(r"public list price:\s*(₹[\d,]+)", re.I)


def _looks_truncated_reply(text: str, finish_reason: str | None) -> bool:
    """Detect Gemini/Groq mid-sentence or 1-word truncations like 'Ar', 'Bhai', 'Ek toh price'."""
    stripped = (text or "").strip()
    if not stripped:
        return True
    if finish_reason and finish_reason.upper() in ("MAX_TOKENS", "LENGTH"):
        return True
    if len(stripped) < 5:
        return True
    words = stripped.split()
    if len(words) <= 2 and stripped[-1] not in ".!?":
        return True
    return False


class LLMRouter:
    def __init__(self) -> None:
        self._cooldown_until: dict[str, float] = {}

    def _in_cooldown(self, provider: str) -> bool:
        return time.monotonic() < self._cooldown_until.get(provider, 0.0)

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool = False,
        max_tokens: int = 240,
        temperature: float = 0.65,
    ) -> tuple[str, str, int]:
        """Returns (text_output, provider_used, latency_ms)."""
        start = time.perf_counter()

        # 1. Try Groq first for ultra-fast conversational TTFT (~180ms) if GROQ_API_KEY is configured
        if settings.groq_api_key.strip() and not self._in_cooldown("groq"):
            try:
                text = await self._call_with_retry(
                    provider="groq",
                    caller=self._call_groq,
                    system_prompt=system_prompt,
                    messages=messages,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
                return text, "groq", int((time.perf_counter() - start) * 1000)
            except Exception as exc:
                logger.warning("Groq LLM failed (%s)", type(exc).__name__)

        # 2. Try Google AI Studio Gemini Flash Free Tier if GEMINI_API_KEY is configured
        if settings.gemini_api_key.strip() and not self._in_cooldown("gemini"):
            try:
                text = await self._call_with_retry(
                    provider="gemini",
                    caller=self._call_gemini,
                    system_prompt=system_prompt,
                    messages=messages,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
                return text, "gemini", int((time.perf_counter() - start) * 1000)
            except Exception as exc:
                logger.warning("Gemini LLM failed (%s)", type(exc).__name__)

        # 3. Deterministic Offline Fallback (Never crashes even with zero API keys or rate limits!)
        text = self._offline_fallback(system_prompt, messages, json_mode)
        return text, "local_rule_fallback", int((time.perf_counter() - start) * 1000)

    async def _call_with_retry(
        self,
        provider: str,
        caller,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
    ) -> str:
        last_exc: Exception | None = None
        current_max_tokens = max_tokens
        for attempt in range(3):
            try:
                text, finish_reason = await caller(
                    system_prompt=system_prompt,
                    messages=messages,
                    json_mode=json_mode,
                    max_tokens=current_max_tokens,
                    temperature=temperature,
                )
                if not json_mode and _looks_truncated_reply(text, finish_reason):
                    logger.warning(
                        "%s returned truncated reply on attempt %d (finish_reason=%s, text=%r)",
                        provider,
                        attempt + 1,
                        finish_reason,
                        text[:60],
                    )
                    if attempt < 2:
                        current_max_tokens = max(current_max_tokens + 180, 420)
                        await asyncio.sleep(0.15)
                        continue
                if text:
                    return text
                raise ValueError(f"{provider} returned empty text")
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                status = exc.response.status_code
                body_preview = (exc.response.text or "")[:200]
                logger.warning(
                    "%s HTTP %d on attempt %d: %s",
                    provider,
                    status,
                    attempt + 1,
                    body_preview,
                )
                # Fast circuit-breaker when quota is exhausted so we don't stall every turn retrying 429s
                if status == 429 and "quota" in body_preview.lower():
                    self._cooldown_until[provider] = time.monotonic() + 30.0
                    raise
                if status in _RETRYABLE_STATUSES and attempt < 1:
                    delay = 0.4 + random.uniform(0.05, 0.2)
                    await asyncio.sleep(delay)
                    continue
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_exc = exc
                logger.warning("%s network/timeout on attempt %d: %s", provider, attempt + 1, exc)
                if attempt < 2:
                    await asyncio.sleep(0.35 + random.uniform(0.05, 0.2))
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                raise
        raise last_exc or RuntimeError(f"{provider} failed after retries")

    async def _call_groq(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
    ) -> tuple[str, str | None]:
        payload: dict = {
            "model": settings.groq_model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.groq_api_key.strip()}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            choice = data["choices"][0]
            content = (choice.get("message", {}).get("content") or "").strip()
            finish_reason = choice.get("finish_reason")
            return content, finish_reason

    async def _call_gemini(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
    ) -> tuple[str, str | None]:
        contents = []
        for m in messages:
            role = "user" if m["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        if not contents:
            contents.append({"role": "user", "parts": [{"text": "Hello"}]})

        gen_cfg: dict = {"maxOutputTokens": max_tokens, "temperature": temperature}
        if settings.gemini_model.startswith("gemini-2.5"):
            # Disable hidden thinking tokens so fast conversational replies don't truncate to 1 word
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent"
        )
        headers = {"x-goog-api-key": settings.gemini_api_key.strip()}
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise ValueError(f"Gemini returned no candidates: {str(data)[:160]}")
            cand = candidates[0]
            parts = cand.get("content", {}).get("parts") or []
            # Concatenate ALL text parts so multi-part responses are never truncated
            full_text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
            finish_reason = cand.get("finishReason")
            return full_text, finish_reason

    def _offline_fallback(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
    ) -> str:
        if json_mode:
            return json.dumps(
                {
                    "tags": [],
                    "resolved_misconceptions": [],
                    "new_customer_claim": None,
                    "approval_satisfied": False,
                }
            )
        last_user = (messages[-1]["content"].lower() if messages else "")
        prompt_lower = system_prompt.lower()
        is_hinglish = "urban indian hinglish" in prompt_lower and "do not use any hindi" not in prompt_lower

        price_match = _LIST_PRICE_RE.search(system_prompt)
        list_price_str = price_match.group(1) if price_match else "this price"

        if "PATIENCE IS EXHAUSTED" in system_prompt:
            return (
                "Dekhiye, mujhe interest nahi hai, please aage call mat kijiye."
                if is_hinglish
                else "Look, I am not interested at all. Please don't call again."
            )
        if "respectfully recognised this isn't the right fit" in system_prompt:
            return (
                "Chaliye, thanks for being honest, appreciate it."
                if is_hinglish
                else "Thank you for being straightforward, I appreciate the honesty."
            )
        if "genuinely convinced by the value" in system_prompt:
            return (
                "Theek hai, sounds fair—payment aur onboarding process bata dijiye."
                if is_hinglish
                else "Alright, that actually sounds fair. Walk me through the payment and onboarding steps."
            )

        if any(k in last_user for k in ("budget", "price", "cost", "fee", "discount", "rate", "kitna", "₹")):
            for line in system_prompt.splitlines():
                if line.strip().startswith("- Budget rule:"):
                    if "Do NOT reveal" in line:
                        return (
                            f"Budget chhodiye, pehle yeh bataiye {list_price_str} mein alag kya mil raha hai?"
                            if is_hinglish
                            else f"Forget my budget for a moment—what actually justifies {list_price_str} over cheaper options?"
                        )
                    for token in line.split():
                        if token.startswith("₹"):
                            clean_amt = token.rstrip(".,")
                            return (
                                f"Dekhiye, hum toh max {clean_amt} ke aas-paas hi soch rahe the."
                                if is_hinglish
                                else f"Honestly, I was only planning to spend around {clean_amt} at most."
                            )

        # Product-agnostic, turn-varied realistic buyer lines (never repeat the same canned line!)
        turn_seed = len(messages) + int(hashlib.md5(last_user.encode("utf-8", errors="ignore")).hexdigest()[:4], 16)
        if is_hinglish:
            pool = [
                f"Sunne mein toh theek lag raha hai, par {list_price_str} ke baad real support ka kya guarantee hai?",
                "Point samajh aaya, par market mein saste options se aapka solution practically kitna alag hai?",
                "Ek minute—agar start karne ke baad expectations match nahi hui, toh refund ya exit policy kya hai?",
                "Aapke existing customers ka concrete result ya proof kya hai? Sirf claims pe trust mushkil hai.",
                "Main compare kar raha hoon abhi—onboarding mein kitna time lagta hai aur hidden charges toh nahi?",
            ]
        else:
            pool = [
                f"That sounds decent on paper, but what proof do I have that support holds up after paying {list_price_str}?",
                "Fair point, though how is this measurably better than cheaper alternatives I'm comparing right now?",
                "Hold on—if this doesn't deliver what you're promising, what written refund or exit terms protect me?",
                "Can you share a concrete customer outcome or verifiable data instead of general sales claims?",
                "I'm still comparing options this week—how quickly does onboarding work and are there any hidden costs?",
            ]
        return pool[turn_seed % len(pool)]


llm_router = LLMRouter()
