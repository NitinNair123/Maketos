"""Multi-Provider LLM Router (Sarvam 105B Primary + Groq Llama 3.3 + Google Gemini Flash) with Zero-Key Local Fallback."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing
import hashlib
import json
import logging
import random
import re
import time
import httpx
from app.config import settings
from app.http_pool import get_shared_http_client

logger = logging.getLogger(__name__)

_VOICE_FAILOVER_SECONDS = 2.0
_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
_LIST_PRICE_RE = re.compile(r"public list price:\s*(₹[\d,]+)", re.I)


def _looks_truncated_reply(text: str, finish_reason: str | None) -> bool:
    """Only flag genuine API truncation (MAX_TOKENS/LENGTH) or <2 chars — never falsely retry blunt 2-word replies."""
    stripped = (text or "").strip()
    if len(stripped) < 2:
        return True
    if finish_reason and finish_reason.upper() in ("MAX_TOKENS", "LENGTH"):
        return True
    return False


class LLMRouter:
    def __init__(self) -> None:
        self._cooldown_until: dict[str, float] = {}
        self._telemetry: dict[str, int] = {
            "sarvam_llm_calls": 0,
            "sarvam_token_factory_calls": 0,
            "fallback_calls": 0,
        }
        self._consecutive_failures: dict[str, int] = {}
        self._voice_stall_until: dict[str, float] = {}

    def get_telemetry_snapshot(self) -> dict[str, int]:
        return dict(self._telemetry)

    def _record_sarvam_success(self, model_override: str | None) -> None:
        self._consecutive_failures["sarvam"] = 0
        target_model = model_override or settings.sarvam_llm_model
        tf_model = (settings.sarvam_token_factory_model or "").strip()
        if tf_model and target_model == tf_model:
            self._telemetry["sarvam_token_factory_calls"] += 1
        else:
            self._telemetry["sarvam_llm_calls"] += 1

    def _record_sarvam_failure(self, exc: Exception) -> None:
        is_5xx = (
            isinstance(exc, httpx.HTTPStatusError)
            and exc.response is not None
            and 500 <= exc.response.status_code < 600
        )
        is_net = isinstance(exc, (httpx.TimeoutException, httpx.NetworkError))
        if is_5xx or is_net:
            fails = self._consecutive_failures.get("sarvam", 0) + 1
            self._consecutive_failures["sarvam"] = fails
            if fails >= 2:
                self._cooldown_until["sarvam"] = time.monotonic() + 30.0

    def _in_cooldown(self, provider: str) -> bool:
        return time.monotonic() < self._cooldown_until.get(provider, 0.0)

    def _provider_order(self) -> list[str]:
        primary = (settings.llm_primary_provider or "sarvam").strip().lower()
        if primary == "groq":
            return ["groq", "sarvam", "gemini"]
        if primary == "gemini":
            return ["gemini", "sarvam", "groq"]
        return ["sarvam", "groq", "gemini"]

    @staticmethod
    def _strip_think_tags(raw: str) -> str:
        text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.I | re.S)
        return text.strip()

    @staticmethod
    def _strip_json_fences(raw: str) -> str:
        text = (raw or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
            text = re.sub(r"\s*```$", "", text)
        return text.strip()

    @classmethod
    def _extract_json_object(cls, raw: str) -> str:
        cleaned = cls._strip_json_fences(cls._strip_think_tags(raw))
        if not cleaned:
            return cleaned
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return cleaned
        except Exception as exc:
            logger.debug("Direct JSON parse failed (%s); falling back to raw_decode", type(exc).__name__)
        decoder = json.JSONDecoder()
        for idx, ch in enumerate(cleaned):
            if ch != "{":
                continue
            try:
                obj, end_idx = decoder.raw_decode(cleaned, idx)
                if isinstance(obj, dict):
                    return cleaned[idx:end_idx]
            except (json.JSONDecodeError, ValueError):
                continue
        return cleaned

    async def generate(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool = False,
        max_tokens: int = 180,
        temperature: float = 0.65,
        model_override: str | None = None,
        session_affinity: str | None = None,
        provider_order_override: list[str] | None = None,
    ) -> tuple[str, str, int]:
        """Returns (text_output, provider_used, latency_ms)."""
        start = time.perf_counter()

        for provider in (provider_order_override or self._provider_order()):
            if provider == "sarvam" and settings.sarvam_api_key.strip() and not self._in_cooldown("sarvam"):
                try:
                    text = await self._call_with_retry(
                        provider="sarvam",
                        caller=lambda **kw: self._call_sarvam(**kw, session_affinity=session_affinity),
                        system_prompt=system_prompt,
                        messages=messages,
                        json_mode=json_mode,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        model_override=model_override,
                    )
                    if json_mode:
                        text = self._extract_json_object(text)
                    self._record_sarvam_success(model_override)
                    return text, "sarvam", int((time.perf_counter() - start) * 1000)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._record_sarvam_failure(exc)
                    logger.warning("Sarvam LLM failed (%s)", type(exc).__name__)

            elif provider == "groq" and settings.groq_api_key.strip() and not self._in_cooldown("groq"):
                try:
                    text = await self._call_with_retry(
                        provider="groq",
                        caller=self._call_groq,
                        system_prompt=system_prompt,
                        messages=messages,
                        json_mode=json_mode,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        model_override=None,
                    )
                    return text, "groq", int((time.perf_counter() - start) * 1000)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Groq LLM failed (%s)", type(exc).__name__)

            elif provider == "gemini" and settings.gemini_api_key.strip() and not self._in_cooldown("gemini"):
                try:
                    text = await self._call_with_retry(
                        provider="gemini",
                        caller=self._call_gemini,
                        system_prompt=system_prompt,
                        messages=messages,
                        json_mode=json_mode,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        model_override=model_override,
                    )
                    return text, "gemini", int((time.perf_counter() - start) * 1000)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Gemini LLM failed (%s)", type(exc).__name__)

        # Deterministic Offline Fallback (Never crashes even with zero API keys or rate limits!)
        text = self._offline_fallback(system_prompt, messages, json_mode)
        return text, "local_rule_fallback", int((time.perf_counter() - start) * 1000)

    async def generate_stream(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int = 180,
        temperature: float = 0.65,
        model_override: str | None = None,
        session_affinity: str | None = None,
        provider_order_override: list[str] | None = None,
        early_voice: bool = False,
    ) -> AsyncGenerator[tuple[str, str], None]:
        """Yields (token_chunk, provider_used) via SSE streaming from Sarvam 105B, Groq, or Gemini with seamless fallback."""
        order = provider_order_override or self._provider_order()
        # Give another caller a fair first try. A silent provider in this call
        # should not cost the next few turns another multi-second pause.
        voice_pair = bool(session_affinity and provider_order_override and order[:2] == ["gemini", "sarvam"]
                          and settings.sarvam_api_key.strip() and not self._in_cooldown("sarvam"))
        if voice_pair and not early_voice and self._voice_stall_until.get(session_affinity, 0) > time.monotonic():
            order = ["sarvam", "gemini", *order[2:]]
        for position, provider in enumerate(order):
            if provider == "sarvam" and settings.sarvam_api_key.strip() and not self._in_cooldown("sarvam"):
                yielded_any = False
                try:
                    async for chunk in self._stream_sarvam(
                        system_prompt=system_prompt,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        model_override=model_override,
                        session_affinity=session_affinity,
                    ):
                        if chunk:
                            yielded_any = True
                            yield chunk, "sarvam"
                    if yielded_any:
                        self._record_sarvam_success(model_override)
                        return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._record_sarvam_failure(exc)
                    logger.warning("Sarvam stream failed (%s)", type(exc).__name__)
                    if yielded_any:
                        return

            elif provider == "groq" and settings.groq_api_key.strip() and not self._in_cooldown("groq"):
                yielded_any = False
                try:
                    async for chunk in self._stream_groq(
                        system_prompt=system_prompt,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        model_override=None,
                    ):
                        if chunk:
                            yielded_any = True
                            yield chunk, "groq"
                    if yielded_any:
                        return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Groq stream failed (%s)", type(exc).__name__)
                    if yielded_any:
                        return

            elif provider == "gemini" and settings.gemini_api_key.strip() and not self._in_cooldown("gemini"):
                yielded_any = False
                can_switch = False
                try:
                    # When the configured next provider is ready, a slow first
                    # token should fail over directly instead of stacking waits.
                    can_switch = bool(position + 1 < len(order) and order[position + 1] == "sarvam"
                                      and settings.sarvam_api_key.strip()
                                      and not self._in_cooldown("sarvam"))
                    # A forecast started during an introduction or price quote
                    # can afford more time without making the caller wait.
                    budget = 1.45 if early_voice else .74
                    deadline = min(_VOICE_FAILOVER_SECONDS, budget) if voice_pair else _VOICE_FAILOVER_SECONDS
                    async for chunk in self._gemini_voice_tokens(
                        first_token_seconds=deadline if can_switch else 3.5,
                        retry=not can_switch,
                        system_prompt=system_prompt,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        model_override=model_override,
                    ):
                        if chunk:
                            yielded_any = True
                            yield chunk, "gemini"
                    if yielded_any:
                        return
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if voice_pair and can_switch and not yielded_any and isinstance(exc, TimeoutError):
                        if len(self._voice_stall_until) >= 512:
                            self._voice_stall_until.pop(next(iter(self._voice_stall_until)))
                        self._voice_stall_until[session_affinity] = time.monotonic() + 25
                    logger.warning("Gemini stream failed (%s)", type(exc).__name__)
                    if yielded_any:
                        return

        # Deterministic Offline Fallback streamed in natural small chunks
        fallback_text = self._offline_fallback(system_prompt, messages, json_mode=False)
        words = fallback_text.split(" ")
        for i in range(0, len(words), 4):
            piece = " ".join(words[i : i + 4])
            if i + 4 < len(words):
                piece += " "
            yield piece, "local_rule_fallback"

    async def _stream_sarvam(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        model_override: str | None = None,
        session_affinity: str | None = None,
    ) -> AsyncGenerator[str, None]:
        headers = {
            "api-subscription-key": settings.sarvam_api_key.strip(),
            "Content-Type": "application/json",
        }
        if session_affinity:
            headers["x-session-affinity"] = session_affinity
        target_model = model_override or settings.sarvam_llm_model
        payload: dict = {
            "model": target_model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        if target_model == "sarvam-105b":
            payload["reasoning_effort"] = "low"
        client = get_shared_http_client()
        async with client.stream(
            "POST",
            "https://api.sarvam.ai/v2/chat/completions",
            headers=headers,
            json=payload,
            timeout=18.0,
        ) as resp:
            if resp.status_code in (401, 403, 429):
                body = (await resp.aread()).decode("utf-8", errors="ignore")[:200]
                if resp.status_code in (401, 403) or "quota" in body.lower() or "rate" in body.lower():
                    self._cooldown_until["sarvam"] = time.monotonic() + 30.0
                resp.raise_for_status()
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    evt = json.loads(data_str)
                    delta = (evt.get("choices") or [{}])[0].get("delta", {}).get("content")
                    if delta:
                        yield str(delta)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("Skipping malformed SSE chunk (%s)", type(exc).__name__)
                    continue

    async def _stream_groq(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        model_override: str | None = None,
    ) -> AsyncGenerator[str, None]:
        payload: dict = {
            "model": model_override or settings.groq_model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        client = get_shared_http_client()
        async with client.stream(
            "POST",
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.groq_api_key.strip()}"},
            json=payload,
            timeout=18.0,
        ) as resp:
            if resp.status_code == 429:
                body = (await resp.aread()).decode("utf-8", errors="ignore")[:200]
                if "quota" in body.lower() or "rate" in body.lower():
                    self._cooldown_until["groq"] = time.monotonic() + 30.0
                resp.raise_for_status()
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    evt = json.loads(data_str)
                    delta = (evt.get("choices") or [{}])[0].get("delta", {}).get("content")
                    if delta:
                        yield str(delta)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("Skipping malformed SSE chunk (%s)", type(exc).__name__)
                    continue

    async def _gemini_voice_tokens(self, *, first_token_seconds=3.5, retry=True, **params):
        """Retry a stalled voice request once, only before any text is returned."""
        for attempt in range(2):
            async with aclosing(self._stream_gemini(**params)) as stream:
                deadline = asyncio.timeout(first_token_seconds)
                try:
                    async with deadline:
                        first = await anext(stream, None)
                except TimeoutError:
                    if not retry or attempt or not deadline.expired():
                        raise
                    logger.warning("Gemini voice first token delayed, restarting once")
                    continue
                if first is not None:
                    yield first
                    async for chunk in stream:
                        yield chunk
                return

    async def _stream_gemini(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        model_override: str | None = None,
    ) -> AsyncGenerator[str, None]:
        contents = []
        for m in messages:
            role = "user" if m["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        if not contents:
            contents.append({"role": "user", "parts": [{"text": "Hello"}]})

        target_model = model_override or settings.gemini_model
        gen_cfg: dict = {"maxOutputTokens": max_tokens, "temperature": temperature}
        if target_model.startswith(("gemini-2.5", "gemini-3.1")):
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": settings.gemini_api_key.strip()}
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        client = get_shared_http_client()
        async with client.stream("POST", url, headers=headers, json=payload, timeout=18.0) as resp:
            if resp.status_code == 429:
                body = (await resp.aread()).decode("utf-8", errors="ignore")[:200]
                if "quota" in body.lower():
                    self._cooldown_until["gemini"] = time.monotonic() + 30.0
                resp.raise_for_status()
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    evt = json.loads(data_str)
                    cands = evt.get("candidates") or []
                    if not cands:
                        continue
                    parts = cands[0].get("content", {}).get("parts") or []
                    text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
                    if text:
                        yield text
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug("Skipping malformed SSE chunk (%s)", type(exc).__name__)
                    continue

    async def _call_with_retry(
        self,
        provider: str,
        caller,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
        model_override: str | None = None,
    ) -> str:
        last_exc: Exception | None = None
        current_max_tokens = max_tokens
        # At most 1 retry (2 total attempts) so we never stall live calls with multi-retry loops
        max_attempts = 2
        for attempt in range(max_attempts):
            try:
                text, finish_reason = await caller(
                    system_prompt=system_prompt,
                    messages=messages,
                    json_mode=json_mode,
                    max_tokens=current_max_tokens,
                    temperature=temperature,
                    model_override=model_override,
                )
                if not json_mode and _looks_truncated_reply(text, finish_reason):
                    logger.warning(
                        "%s returned truncated reply on attempt %d (finish_reason=%s, text=%r)",
                        provider,
                        attempt + 1,
                        finish_reason,
                        text[:60],
                    )
                    if attempt + 1 < max_attempts:
                        current_max_tokens = max(current_max_tokens + 120, 280)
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
                # Fast circuit-breaker when auth fails or quota is exhausted so we don't stall every turn retrying
                if status in (401, 403) and provider == "sarvam":
                    self._cooldown_until[provider] = time.monotonic() + 30.0
                    raise
                if status == 429 and "quota" in body_preview.lower():
                    self._cooldown_until[provider] = time.monotonic() + 30.0
                    raise
                if status in _RETRYABLE_STATUSES and attempt + 1 < max_attempts:
                    delay = 0.3 + random.uniform(0.05, 0.15)
                    await asyncio.sleep(delay)
                    continue
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_exc = exc
                logger.warning("%s network/timeout on attempt %d: %s", provider, attempt + 1, exc)
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(0.25)
                    continue
                raise
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_exc = exc
                raise
        raise last_exc or RuntimeError(f"{provider} failed after retries")

    async def _call_sarvam(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
        model_override: str | None = None,
        session_affinity: str | None = None,
    ) -> tuple[str, str | None]:
        headers = {
            "api-subscription-key": settings.sarvam_api_key.strip(),
            "Content-Type": "application/json",
        }
        if session_affinity:
            headers["x-session-affinity"] = session_affinity

        sys_text = system_prompt
        if json_mode and "json" not in sys_text.lower():
            sys_text = f"{sys_text}\nRespond ONLY with valid JSON."

        target_model = model_override or settings.sarvam_llm_model
        payload: dict = {
            "model": target_model,
            "messages": [{"role": "system", "content": sys_text}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if target_model == "sarvam-105b":
            payload["reasoning_effort"] = "low"
        client = get_shared_http_client()
        try:
            resp = await client.post(
                "https://api.sarvam.ai/v2/chat/completions",
                headers=headers,
                json=payload,
                timeout=18.0,
            )
            if json_mode and "response_format" in payload and resp.status_code in (400, 422):
                retry_payload = dict(payload)
                retry_payload.pop("response_format", None)
                resp = await client.post(
                    "https://api.sarvam.ai/v2/chat/completions",
                    headers=headers,
                    json=retry_payload,
                    timeout=18.0,
                )
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if (
                json_mode
                and "response_format" in payload
                and exc.response is not None
                and exc.response.status_code in (400, 422)
            ):
                retry_payload = dict(payload)
                retry_payload.pop("response_format", None)
                resp = await client.post(
                    "https://api.sarvam.ai/v2/chat/completions",
                    headers=headers,
                    json=retry_payload,
                    timeout=18.0,
                )
                resp.raise_for_status()
            else:
                raise
        data = resp.json()
        choice = data["choices"][0]
        raw_content = (choice.get("message", {}).get("content") or "").strip()
        content = self._strip_think_tags(raw_content)
        if json_mode:
            content = self._extract_json_object(content)
        finish_reason = choice.get("finish_reason")
        return content, finish_reason

    async def _call_groq(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        json_mode: bool,
        max_tokens: int,
        temperature: float,
        model_override: str | None = None,
    ) -> tuple[str, str | None]:
        payload: dict = {
            "model": model_override or settings.groq_model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        client = get_shared_http_client()
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.groq_api_key.strip()}"},
            json=payload,
            timeout=15.0,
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
        model_override: str | None = None,
    ) -> tuple[str, str | None]:
        contents = []
        for m in messages:
            role = "user" if m["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        if not contents:
            contents.append({"role": "user", "parts": [{"text": "Hello"}]})

        target_model = model_override or settings.gemini_model
        gen_cfg: dict = {"maxOutputTokens": max_tokens, "temperature": temperature}
        if target_model.startswith(("gemini-2.5", "gemini-3.1")):
            # Disable hidden thinking tokens so fast conversational replies stay low-latency
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent"
        headers = {"x-goog-api-key": settings.gemini_api_key.strip()}
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        client = get_shared_http_client()
        resp = await client.post(url, headers=headers, json=payload, timeout=18.0)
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
        self._telemetry["fallback_calls"] += 1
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
