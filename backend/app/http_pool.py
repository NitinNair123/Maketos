"""Shared loop-safe persistent httpx.AsyncClient pool to eliminate per-turn TCP+TLS handshake overhead."""

import asyncio
import httpx

_CLIENTS: dict[int, httpx.AsyncClient] = {}


def get_shared_http_client() -> httpx.AsyncClient:
    """Return a persistent keep-alive AsyncClient bound to the current event loop."""
    loop_id = id(asyncio.get_running_loop())
    client = _CLIENTS.get(loop_id)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            http2=False,
            limits=httpx.Limits(
                max_keepalive_connections=20,
                max_connections=40,
                keepalive_expiry=60.0,
            ),
            timeout=httpx.Timeout(connect=6.0, read=18.0, write=10.0, pool=5.0),
        )
        _CLIENTS[loop_id] = client
    return client


async def close_shared_http_clients() -> None:
    """Close all pooled HTTP clients cleanly during app shutdown."""
    for client in list(_CLIENTS.values()):
        if not client.is_closed:
            await client.aclose()
    _CLIENTS.clear()
