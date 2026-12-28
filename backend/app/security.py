"""Core Security Hardening: Rate Limiting, Client IP Extraction, Pure ASGI Security Headers."""

from __future__ import annotations

import gzip
import json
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


class _RequestBodyTooLargeError(Exception):
    pass


class RequestBodySizeLimitMiddleware:
    """Pure ASGI middleware enforcing request body size limits without buffering SSE responses."""

    DEFAULT_MAX_BYTES = 2 * 1024 * 1024  # 2 MB
    LARGE_MAX_BYTES = 12 * 1024 * 1024   # 12 MB for audio/doc uploads & content studio

    def __init__(self, app) -> None:
        self.app = app

    @classmethod
    def _max_bytes_for_path(cls, path: str) -> int:
        if (
            path.startswith("/api/content-studio")
            or "/documents" in path
            or path.endswith("/document/parse")
            or "/turn" in path
            or (path.startswith("/api/sessions/") and path.endswith("/end"))
            or path.endswith("/debrief/dictate")
        ):
            return cls.LARGE_MAX_BYTES
        return cls.DEFAULT_MAX_BYTES

    @staticmethod
    async def _send_413(send, limit_bytes: int) -> None:
        limit_mb = limit_bytes // (1024 * 1024)
        body = json.dumps({"detail": f"Request body too large (max {limit_mb} MB)."}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("latin-1")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        if method in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        limit = self._max_bytes_for_path(scope.get("path") or "")
        for name, value in scope.get("headers") or []:
            if name.lower() == b"content-length":
                try:
                    content_length = int(value.decode("latin-1").strip())
                except (ValueError, UnicodeDecodeError):
                    content_length = 0
                if content_length > limit:
                    await self._send_413(send, limit)
                    return
                break

        bytes_seen = 0
        response_started = False

        async def limited_receive():
            nonlocal bytes_seen
            message = await receive()
            if message.get("type") == "http.request":
                bytes_seen += len(message.get("body") or b"")
                if bytes_seen > limit:
                    raise _RequestBodyTooLargeError()
            return message

        async def tracking_send(message) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _RequestBodyTooLargeError:
            if not response_started:
                await self._send_413(send, limit)


class SafeGZipMiddleware:
    """Pure ASGI GZip middleware that compresses JSON/text responses while strictly skipping SSE streams."""

    _COMPRESSIBLE_TYPES = {b"application/json", b"text/plain"}

    def __init__(self, app, min_size: int = 512, compresslevel: int = 5) -> None:
        self.app = app
        self.min_size = min_size
        self.compresslevel = compresslevel

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        if method == "HEAD":
            await self.app(scope, receive, send)
            return

        accept_encoding = ""
        for name, value in scope.get("headers") or []:
            if name.lower() == b"accept-encoding":
                accept_encoding = value.decode("latin-1").lower()
                break
        if "gzip" not in accept_encoding:
            await self.app(scope, receive, send)
            return

        should_buffer = False
        passthrough = False
        start_message: dict | None = None
        body_chunks: list[bytes] = []

        async def send_with_safe_gzip(message) -> None:
            nonlocal should_buffer, passthrough, start_message

            if passthrough:
                await send(message)
                return

            if message["type"] == "http.response.start":
                status = message.get("status", 200)
                raw_headers = message.get("headers") or []
                content_type = b""
                has_encoding = False
                for k, v in raw_headers:
                    lk = k.lower()
                    if lk == b"content-type":
                        content_type = v.split(b";", 1)[0].strip().lower()
                    elif lk == b"content-encoding":
                        has_encoding = True

                # Strictly never buffer or compress SSE streams
                if (
                    content_type == b"text/event-stream"
                    or has_encoding
                    or status < 200
                    or status in (204, 304)
                    or content_type not in self._COMPRESSIBLE_TYPES
                ):
                    passthrough = True
                    await send(message)
                    return

                should_buffer = True
                start_message = message
                return

            if message["type"] == "http.response.body" and should_buffer and start_message is not None:
                body_chunks.append(message.get("body") or b"")
                if message.get("more_body", False):
                    return

                full_body = b"".join(body_chunks)
                raw_headers = [
                    (k, v)
                    for k, v in (start_message.get("headers") or [])
                    if k.lower() != b"content-length"
                ]

                if len(full_body) >= self.min_size:
                    compressed = gzip.compress(full_body, compresslevel=self.compresslevel)
                    out_body = compressed
                    raw_headers.append((b"content-encoding", b"gzip"))
                    vary_idx = next(
                        (i for i, (k, _) in enumerate(raw_headers) if k.lower() == b"vary"),
                        None,
                    )
                    if vary_idx is None:
                        raw_headers.append((b"vary", b"Accept-Encoding"))
                    else:
                        existing_vary = raw_headers[vary_idx][1]
                        if b"accept-encoding" not in existing_vary.lower():
                            raw_headers[vary_idx] = (
                                raw_headers[vary_idx][0],
                                existing_vary + b", Accept-Encoding",
                            )
                else:
                    out_body = full_body

                raw_headers.append((b"content-length", str(len(out_body)).encode("latin-1")))
                start_message["headers"] = raw_headers
                await send(start_message)
                await send({"type": "http.response.body", "body": out_body, "more_body": False})
                return

            await send(message)

        await self.app(scope, receive, send_with_safe_gzip)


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
