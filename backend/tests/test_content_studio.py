"""Unit and API tests for Sarvam Content Studio voice cloning (0 paid credits)."""

from __future__ import annotations

import base64
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.auth import auth_router
from app.api.content_studio import _MAX_AUDIO_BYTES, router as content_studio_router
from app.config import settings
from app.engines.content_studio import (
    list_cloned_voices,
    reset_content_studio_cooldown,
)
from tests.auth_helpers import login_as_admin


def _build_test_app() -> FastAPI:
    test_app = FastAPI()
    test_app.include_router(auth_router)
    test_app.include_router(content_studio_router)
    return test_app


@pytest.mark.asyncio
async def test_content_studio_requires_auth():
    reset_content_studio_cooldown()
    test_app = _build_test_app()
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        assert (await client.get("/api/content-studio/voices")).status_code == 401
        assert (
            await client.post(
                "/api/content-studio/preview",
                json={"voice_id": "v1", "text": "Namaste", "silent_dev": True},
            )
        ).status_code == 401
        assert (await client.delete("/api/content-studio/voices/v1")).status_code == 401


@pytest.mark.asyncio
async def test_content_studio_list_create_delete_and_size_limit():
    reset_content_studio_cooldown()
    test_app = _build_test_app()

    fake_list_resp = httpx.Response(
        200,
        json={"status": "success", "data": {"voices": [{"voice_id": "clone_1", "name": "Aarav"}]}},
        request=httpx.Request("GET", "https://api.sarvam.ai/voices"),
    )
    fake_create_resp = httpx.Response(
        201,
        json={"status": "success", "data": {"voice_id": "clone_2", "status": "saved"}},
        request=httpx.Request("POST", "https://api.sarvam.ai/voices/create"),
    )
    fake_delete_resp = httpx.Response(
        200,
        json={"deleted": True},
        request=httpx.Request("DELETE", "https://api.sarvam.ai/voices/clone_2"),
    )

    mock_client = AsyncMock()
    mock_client.get.return_value = fake_list_resp
    mock_client.post.return_value = fake_create_resp
    mock_client.delete.return_value = fake_delete_resp

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        await login_as_admin(client)

        with (
            patch.object(settings, "sarvam_api_key", "sk_test_mock"),
            patch("app.engines.content_studio.get_shared_http_client", return_value=mock_client),
        ):
            r_list = await client.get("/api/content-studio/voices")
            assert r_list.status_code == 200
            body_list = r_list.json()
            assert body_list["provider"] == "sarvam_content_studio"
            assert len(body_list["voices"]) == 1
            assert body_list["voices"][0]["voice_id"] == "clone_1"

            r_create = await client.post(
                "/api/content-studio/voices",
                data={"name": "Meera", "language": "ta-IN", "description": "Warm sales rep voice"},
                files={"audio_file": ("sample.wav", b"RIFFfakewavbytes", "audio/wav")},
            )
            assert r_create.status_code == 200
            body_create = r_create.json()
            assert body_create["ok"] is True
            assert body_create["status"] == "created"
            assert body_create["voice"]["voice_id"] == "clone_2"
            assert body_create["voice"]["name"] == "Meera"
            assert mock_client.post.call_args.kwargs["data"]["language"] == "ta-IN"
            assert mock_client.post.await_count == 1

            # Oversized upload must be rejected before calling upstream
            r_big = await client.post(
                "/api/content-studio/voices",
                data={"name": "TooBig"},
                files={"audio_file": ("big.wav", b"0" * (_MAX_AUDIO_BYTES + 1), "audio/wav")},
            )
            assert r_big.status_code == 413
            assert mock_client.post.await_count == 1

            r_del = await client.delete("/api/content-studio/voices/clone_2")
            assert r_del.status_code == 200
            body_del = r_del.json()
            assert body_del["ok"] is True
            assert body_del["status"] == "deleted"
            assert body_del["voice_id"] == "clone_2"
            assert mock_client.delete.await_count == 1


@pytest.mark.asyncio
async def test_content_studio_preview_silent_dev_no_key_and_mocked():
    reset_content_studio_cooldown()
    test_app = _build_test_app()
    fake_audio_b64 = base64.b64encode(b"mock-audio-payload").decode("ascii")
    fake_synth_resp = httpx.Response(
        200,
        json={"audio_b64": fake_audio_b64, "mime_type": "audio/wav"},
        request=httpx.Request("POST", "https://api.sarvam.ai/voices/clone"),
    )
    mock_client = AsyncMock()
    mock_client.post.return_value = fake_synth_resp

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        await login_as_admin(client)

        with (
            patch.object(settings, "sarvam_api_key", "sk_test_mock"),
            patch("app.engines.content_studio.get_shared_http_client", return_value=mock_client),
        ):
            r_silent = await client.post(
                "/api/content-studio/preview",
                json={"voice_id": "clone_1", "text": "Namaste!", "language_code": "hi-IN", "silent_dev": True},
            )
            assert r_silent.status_code == 200
            assert r_silent.json()["use_browser_speech_fallback"] is True
            assert r_silent.json()["audio_base64"] is None
            assert mock_client.post.await_count == 0

            r_live = await client.post(
                "/api/content-studio/preview",
                json={"voice_id": "clone_1", "text": "Namaste!", "language_code": "hi-IN", "silent_dev": False},
            )
            assert r_live.status_code == 200
            assert mock_client.post.call_args.kwargs["files"]["voice_id"] == (None, "clone_1")
            live_body = r_live.json()
            assert live_body["use_browser_speech_fallback"] is False
            assert live_body["audio_base64"] == fake_audio_b64
            assert live_body["audio_mime_type"] == "audio/wav"
            assert isinstance(live_body["latency_ms"], int)
            assert mock_client.post.await_count == 1

        with (
            patch.object(settings, "sarvam_api_key", ""),
            patch("app.engines.content_studio.get_shared_http_client", return_value=mock_client),
        ):
            r_nokey = await client.post(
                "/api/content-studio/preview",
                json={"voice_id": "clone_1", "text": "Hello", "silent_dev": False},
            )
            assert r_nokey.status_code == 200
            assert r_nokey.json()["use_browser_speech_fallback"] is True
            assert mock_client.post.await_count == 1


@pytest.mark.asyncio
async def test_content_studio_cooldown_on_401_403_429():
    for status_code in (401, 403, 429):
        reset_content_studio_cooldown()
        err_resp = httpx.Response(
            status_code,
            json={"error": "rate_or_auth"},
            request=httpx.Request("GET", "https://api.sarvam.ai/voices"),
        )
        ok_resp = httpx.Response(
            200,
            json={"voices": [{"voice_id": "after_reset"}]},
            request=httpx.Request("GET", "https://api.sarvam.ai/voices"),
        )
        mock_client = AsyncMock()
        mock_client.get.side_effect = [err_resp, ok_resp]

        with (
            patch.object(settings, "sarvam_api_key", "sk_test_mock"),
            patch("app.engines.content_studio.get_shared_http_client", return_value=mock_client),
        ):
            assert await list_cloned_voices() == []
            assert mock_client.get.await_count == 1

            # Second call is short-circuited by cooldown
            assert await list_cloned_voices() == []
            assert mock_client.get.await_count == 1

            # After reset, upstream is called again
            reset_content_studio_cooldown()
            voices = await list_cloned_voices()
            assert len(voices) == 1
            assert voices[0]["voice_id"] == "after_reset"
            assert mock_client.get.await_count == 2
