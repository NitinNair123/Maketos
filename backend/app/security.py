"""Core Security Hardening: Rate Limiting, Client IP Extraction, Pure ASGI Security Headers."""

from __future__ import annotations

import math
import time
from collections import deque
from fastapi import HTTPException, Request
from app.config import settings


def get_client_ip(request: Request) -> str:
    peer_host = request.client.host if request.client and request.client.host else ""
    # Only trust proxy-injected IP headers when the direct TCP peer is local Nginx / cloudflared
    if peer_host in {"127.0.0.1", "::1"}:
        cf_ip = request.headers.get("cf-connecting-ip", "").strip()
        if cf_ip:
            return cf_ip[:64]
        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            return real_ip[:64]
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first_hop = forwarded.split(",", 1)[0].strip()
            if first_hop:
                return first_hop[:64]
    return peer_host[:64] if peer_host else "unknown"


class SlidingWindowRateLimiter:
    """Thread-safe/async-safe single-process sliding window limiter with bounded key cardinality."""

    def __init__(self, max_events: int, window_seconds: int, max_keys: int = 5000) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._buckets: dict[str, deque[float]] = {}

    def _prune_key(self, key: str, now: float) -> deque[float] | None:
        bucket = self._buckets.get(key)
        if not bucket:
            return None
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            self._buckets.pop(key, None)
            return None
        return bucket

    def _evict_if_full(self, now: float) -> None:
        if len(self._buckets) < self.max_keys:
            return
        # First drop expired keys
        for key in list(self._buckets.keys()):
            self._prune_key(key, now)
        # If still over cap, drop oldest entries
        while len(self._buckets) >= self.max_keys:
            oldest_key = next(iter(self._buckets))
            self._buckets.pop(oldest_key, None)

    def check_or_raise(self, key: str, detail: str = "Too many requests. Please slow down and try again.") -> None:
        now = time.monotonic()
        bucket = self._prune_key(key, now)
        if bucket and len(bucket) >= self.max_events:
            retry_after = max(1, int(math.ceil(self.window_seconds - (now - bucket[0]))))
            raise HTTPException(
                status_code=429,
                detail=detail,
                headers={"Retry-After": str(retry_after)},
            )

    def record(self, key: str) -> None:
        now = time.monotonic()
        self._evict_if_full(now)
        bucket = self._prune_key(key, now)
        if bucket is None:
            bucket = deque()
            self._buckets[key] = bucket
        bucket.append(now)

    def hit_or_raise(self, key: str, detail: str = "Too many requests. Please slow down and try again.") -> None:
        self.check_or_raise(key, detail=detail)
        self.record(key)

    def clear(self, key: str) -> None:
        self._buckets.pop(key, None)

    def reset_all(self) -> None:
        self._buckets.clear()


# Login brute-force protection: max 8 failed attempts per 15 min per (IP, identifier)
login_limiter = SlidingWindowRateLimiter(max_events=8, window_seconds=900)
password_change_limiter = SlidingWindowRateLimiter(max_events=5, window_seconds=900)

# Per-user burst rate limiters for expensive routes
session_create_limiter = SlidingWindowRateLimiter(max_events=12, window_seconds=60)
turn_limiter = SlidingWindowRateLimiter(max_events=30, window_seconds=60)
speculate_limiter = SlidingWindowRateLimiter(max_events=30, window_seconds=60)
translate_limiter = SlidingWindowRateLimiter(max_events=10, window_seconds=60)
onboarding_limiter = SlidingWindowRateLimiter(max_events=10, window_seconds=60)


class SecurityHeadersMiddleware:
    """Pure ASGI middleware that injects hardened HTTP headers without buffering SSE streams."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in raw_headers}

                def _add(name: str, value: str) -> None:
                    bname = name.lower().encode("latin-1")
                    if bname not in existing:
                        raw_headers.append((bname, value.encode("latin-1")))
                        existing.add(bname)

                _add("X-Content-Type-Options", "nosniff")
                _add("X-Frame-Options", "DENY")
                _add("Referrer-Policy", "strict-origin-when-cross-origin")
                _add("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
                if settings.is_production:
                    _add("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

                message["headers"] = raw_headers
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


def validate_production_security() -> None:
    """Fail fast on startup if production mode is misconfigured."""
    if not settings.is_production:
        return
    secret = (settings.auth_secret_key or "").strip()
    if len(secret) < 32:
        raise RuntimeError(
            "Production startup blocked: AUTH_SECRET_KEY must be set to at least 32 random characters."
        )
    if not (settings.admin_password or "").strip() or len(settings.admin_password.strip()) < 12:
        raise RuntimeError(
            "Production startup blocked: ADMIN_PASSWORD must be set to at least 12 characters."
        )
    if not (settings.limited_password or "").strip() or len(settings.limited_password.strip()) < 12:
        raise RuntimeError(
            "Production startup blocked: LIMITED_PASSWORD must be set to at least 12 characters."
        )
