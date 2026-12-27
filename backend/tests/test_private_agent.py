import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.api.cowork import _coach_turn, _practice_enabled
from app.config import settings


@pytest.mark.asyncio
async def test_hosted_coach_owner_and_stream():
    with (patch.object(settings, "sarvam_practice_owner_id", "owner"),
          patch.object(settings, "sarvam_practice_agent_id", "test"),
          patch.object(settings, "sarvam_api_key", "test")):
        assert not _practice_enabled(SimpleNamespace(id="other"))
        assert _practice_enabled(SimpleNamespace(id="owner"))
        request = httpx.Request("POST", "https://example.com")
        start = httpx.Response(201, json={"id":"sample"}, request=request)
        events = [{"type":"reasoning-delta","delta":"ignore"}, {"type":"text-delta","delta":"Try"},
                  {"type":"text-delta","delta":" again"}, {"type":"finish"}]
        stream = httpx.Response(200, text="\n".join("data: "+json.dumps(e) for e in events), request=request)
        client = AsyncMock()
        client.get.return_value = httpx.Response(200, json={"scope":"user","isOwnedByMe":True}, request=request)
        client.post.side_effect = [start, stream, start, httpx.Response(200, text="", request=request)]
        with patch("app.api.cowork.get_shared_http_client", return_value=client):
            assert await _coach_turn("discovery", 30) == "Try again"
            prompt = client.post.call_args.kwargs["json"]["message"]["parts"][0]["text"]
            assert set(json.loads(prompt)) == {"skill","goal","difficulty","score"}
            with pytest.raises(ValueError):
                await _coach_turn("discovery", None)
            client.get.return_value = httpx.Response(200, json={"scope":"workspace","isOwnedByMe":True}, request=request)
            with pytest.raises(ValueError, match="Private agent required"):
                await _coach_turn("discovery", 10)
            assert client.post.await_count == 4
