"""Structured JSON logging, X-Request-ID tracing, Server-Timing, and rolling p50/p95/p99 API latency monitor."""

from __future__ import annotations

import collections
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone

logger = logging.getLogger("pitchcraft.access")

_WINDOW_SIZE = 500
_UUID_RE = re.compile(r"/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

_global_samples: collections.deque[float] = collections.deque(maxlen=_WINDOW_SIZE)
_route_samples: dict[str, collections.deque[float]] = {}
_error_5xx_count: int = 0
_total_requests: int = 0


def _normalize_route(path: str) -> str:
    return _UUID_RE.sub("/{id}", path)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 1)


def record_request_metric(path: str, duration_ms: float, status_code: int) -> None:
    global _error_5xx_count, _total_requests
    _total_requests += 1
    if status_code >= 500:
        _error_5xx_count += 1
    _global_samples.append(duration_ms)
    norm = _normalize_route(path)
    bucket = _route_samples.get(norm)
    if bucket is None:
        if len(_route_samples) >= 64:
            # Avoid unbounded dict growth from arbitrary 404 paths
            return
        bucket = collections.deque(maxlen=120)
        _route_samples[norm] = bucket
    bucket.append(duration_ms)


def get_latency_metrics() -> dict:
    vals = sorted(_global_samples)
    routes_summary: dict[str, dict] = {}
    for route, dq in sorted(_route_samples.items()):
        rv = sorted(dq)
        if rv:
            routes_summary[route] = {
                "count": len(rv),
                "p50_ms": _percentile(rv, 50),
                "p95_ms": _percentile(rv, 95),
            }
    return {
        "total_requests": _total_requests,
        "window_size": len(vals),
        "p50_ms": _percentile(vals, 50),
        "p95_ms": _percentile(vals, 95),
        "p99_ms": _percentile(vals, 99),
        "error_5xx_count": _error_5xx_count,
        "routes": routes_summary,
    }


class ObservabilityMiddleware:
    """Pure-ASGI middleware (SSE-safe, zero body buffering) adding X-Request-ID, Server-Timing & JSON logs."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        track = path.startswith("/api/") or path.startswith("/health")

        headers_in = {k.lower(): v for k, v in scope.get("headers", [])}
        raw_rid = headers_in.get(b"x-request-id")
        request_id = (
            raw_rid.decode("latin-1", "ignore")[:48]
            if raw_rid
            else uuid.uuid4().hex[:12]
        )

        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 200))
                dur_ms = (time.perf_counter() - start) * 1000.0
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("latin-1", "ignore")))
                headers.append((b"server-timing", f"app;dur={dur_ms:.1f}".encode("latin-1")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if track:
                dur_ms = round((time.perf_counter() - start) * 1000.0, 1)
                record_request_metric(path, dur_ms, status_code)
                logger.info(
                    json.dumps(
                        {
                            "ts": datetime.now(timezone.utc).isoformat(),
                            "request_id": request_id,
                            "method": method,
                            "path": _normalize_route(path),
                            "status": status_code,
                            "duration_ms": dur_ms,
                        }
                    )
                )
